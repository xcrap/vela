# File, search and compression results on macOS

2 passes of at least 24 rounds over 191 cases, with 975 comparisons. `bench/io/compare.py` measured them and wrote this page from the files in `raw`.

| Rivals | CPU time | Wall time |
| --- | --- | --- |
| Native programs | 361 win, 122 tie, 21 undecided, 14 inconclusive, 231 loss | 346 win, 130 tie, 22 undecided, 12 inconclusive, 239 loss |
| Libraries in another language | 105 win, 5 tie, 1 undecided, 31 loss | 105 win, 6 tie, 31 loss |
| Whole tools | 66 win, 2 tie, 1 undecided, 1 inconclusive, 14 loss | 62 win, 1 tie, 2 undecided, 1 inconclusive, 18 loss |

In **52 of 190 cases** one Vela program wins on CPU time against every native rival. In **92 of 190 cases** every Vela program loses to at least one of them. The remaining 46 are neither, because of ties or unclear results. Counting libraries and whole tools too, Vela wins 48 of 191. The table above counts every pair of programs, and some cases have several Vela programs. Where a case has several numbers of workers, a rival counts with each of them and Vela only with its default.

A win needs a median CPU time at least 3% lower and a paired sign test that holds after dividing 0.05 by 975 comparisons, in both passes. A loss is the reverse. A tie is a gap below 3% in both. Passes that disagree leave a row undecided, and the rest is inconclusive.

CPU time belongs to the whole process and its children, startup included. Ratios are Vela's time over the rival's, for pass 1 and pass 2, so lower is better. Load is the median load average of the whole Mac during each pass. Parallel programs trade CPU time for wall time, so read both.

## Findings

Written by hand from the tables below, mostly with the numbers of pass 1.

**More workers are not always faster, in any of the three languages.** On 10,000 small files, Vela's default of 10 workers needs three times the CPU time of its own form with six: 2,166 against 719 ms in "hash tiny", and 2,230 against 736 ms in "copy tiny". Rust needs 2,194 against 693 ms and 2,236 against 706 ms, and Blood 2,182 against 703 ms and 2,218 against 710 ms. So this does not come from Vela's pool. We did not look for the cause. The rows "scale tiny" hash the same files:

| Workers | Vela CPU | Rust CPU | Blood CPU | Vela wall | Rust wall | Blood wall |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 166 ms | 159 ms | 159 ms | 167 ms | 159 ms | 160 ms |
| 4 | 348 ms | 265 ms | 268 ms | 86 ms | 69 ms | 69 ms |
| 6 | 723 ms | 694 ms | 701 ms | 122 ms | 118 ms | 119 ms |
| 10 | 2,173 ms | 2,196 ms | 2,176 ms | 219 ms | 224 ms | 223 ms |

Here ten workers take longer than a plain loop. Four were the fastest, and there Vela needs more CPU time and more wall time than Rust and Blood.

**One byte of a 1 GiB file depends on the kind of mapping.** `fs.map` loads the whole file ahead and takes 22.9 ms, like memmap2 with `WillNeed` (23.7 ms). `fs.mapSparse` is made for this case and takes 2.5 ms, like Blood's `mmap_ro` (2.6 ms). Plain memmap2 takes 1.2 ms and beats both Vela forms.

**In "print short lines" Blood takes 1.4 ms and Vela 138.8 ms,** because Blood collects its output and writes it in large pieces. Vela's `print` makes one system call per line, as Rust's `println!` does (136.4 ms). In "emit short lines" all three collect their output. Vela takes 20.2 ms there and Blood 18.8 ms.

## By section

CPU time only. A case is won if one Vela program beats every native rival, and lost if every Vela program loses to at least one.

| Section | Cases won | Cases lost | Native programs | Libraries in another language | Whole tools |
| --- | --- | --- | --- | --- | --- |
| Whole files and reads at a position | 2 of 21 | 1 of 21 | 26 win, 69 tie, 7 undecided, 4 inconclusive, 2 loss | none | none |
| Mapped files | 1 of 16 | 9 of 16 | 85 win, 13 tie, 4 undecided, 6 inconclusive, 76 loss | none | none |
| Lines, blocks and output in constant space | 1 of 8 | 5 of 8 | 19 win, 3 tie, 1 inconclusive, 18 loss | none | 4 win, 1 undecided, 2 loss |
| Byte and substring search in memory | 11 of 27 | 11 of 27 | 51 win, 8 tie, 12 loss | 20 win, 1 undecided, 2 loss | none |
| Directory traversal and source search | 0 of 5 | 2 of 5 | 2 win, 6 tie, 8 loss | none | 17 win |
| Regular expressions over a log | 18 of 21 | 1 of 21 | 38 win, 2 tie, 1 undecided, 1 loss | none | 27 win, 1 loss |
| DEFLATE compression | 2 of 30 | 27 of 30 | 34 win, 7 tie, 49 loss | 35 win, 5 tie, 20 loss | none |
| DEFLATE decompression | 7 of 29 | 17 of 29 | 59 win, 3 tie, 2 undecided, 23 loss | 46 win, 9 loss | none |
| CRC-32 and Adler-32 | 2 of 2 | 0 of 2 | 3 win | 4 win | none |
| Parallel work over many files | 1 of 13 | 11 of 13 | 33 win, 9 tie, 6 undecided, 2 inconclusive, 33 loss | none | 2 win |
| Startup and the homepage tasks as whole programs | 2 of 6 | 3 of 6 | 6 win, 1 undecided, 1 inconclusive, 4 loss | none | 4 win, 1 inconclusive, 1 loss |
| gzip and gunzip as whole programs | 5 of 12 | 5 of 12 | 5 win, 2 tie, 5 loss | none | 12 win, 2 tie, 10 loss |

## Losses and undecided rows

| Case | Vela | Rival | Vela CPU ms | Rival CPU ms | CPU ratio | CPU verdict | Wall ratio | Wall verdict | Load |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | --- | ---: |
| print short lines | vela print | blood std | 138.79 / 139.15 | 1.39 / 1.37 | 99.82 / 101.46 | loss | 74.96 / 76.39 | loss | 2 / 3 |
| map one 1 GiB | vela map | rust memmap2 | 22.89 / 22.69 | 1.20 / 1.24 | 19.15 / 18.26 | loss (noisy) | 15.35 / 14.63 | loss | 2 / 2 |
| copy tiny | vela | rust one | 2229.6 / 2226.7 | 146.0 / 146.1 | 15.27 / 15.24 | loss | 1.53 / 1.53 | loss | 7 / 7 |
| count lines 1GB | vela blocks | blood tuned | 1013.90 / 1011.97 | 67.65 / 67.60 | 14.99 / 14.97 | loss (noisy) | 14.85 / 14.84 | loss | 3 / 3 |
| count lines 1GB | vela blocks | rust tuned | 1013.90 / 1011.97 | 74.63 / 74.55 | 13.59 / 13.58 | loss (noisy) | 13.47 / 13.46 | loss | 3 / 3 |
| hash tiny | vela | rust one | 2166.4 / 2171.8 | 167.2 / 167.3 | 12.96 / 12.99 | loss | 1.30 / 1.30 | loss | 7 / 7 |
| count lines 50MB | vela blocks | blood tuned | 53.43 / 53.41 | 4.21 / 4.10 | 12.70 / 13.04 | loss (noisy) | 11.28 / 11.67 | loss | 3 / 3 |
| count lines 50MB | vela blocks | rust tuned | 53.43 / 53.41 | 4.50 / 4.39 | 11.87 / 12.17 | loss (noisy) | 10.73 / 10.98 | loss | 3 / 3 |
| map one 1 GiB | vela map | blood mmap_ro | 22.89 / 22.69 | 2.58 / 2.49 | 8.86 / 9.10 | loss (noisy) | 8.35 / 8.46 | loss | 2 / 2 |
| map one 256 MiB | vela map | rust memmap2 | 6.16 / 6.19 | 1.02 / 1.01 | 6.06 / 6.10 | loss (noisy) | 4.97 / 5.04 | loss | 2 / 2 |
| search: equal blocks of 20 | vela | blood | 13.07 / 13.06 | 2.25 / 2.25 | 5.80 / 5.81 | loss | 4.98 / 5.01 | loss | 2 / 3 |
| copy tiny | vela 6 workers | rust one | 735.6 / 736.6 | 146.0 / 146.1 | 5.04 / 5.04 | loss | 0.84 / 0.84 | win | 7 / 7 |
| map one 256 MiB | vela map | blood mmap_ro | 6.16 / 6.19 | 1.23 / 1.23 | 5.01 / 5.01 | loss (noisy) | 4.22 / 4.24 | loss | 2 / 2 |
| compress-9-random-4m | vela | blood | 12.62 / 12.53 | 2.65 / 2.65 | 4.76 / 4.73 | loss | 4.10 / 4.06 | loss | 3 / 2 |
| copy large | vela | rust one | 96.45 / 96.98 | 21.16 / 21.31 | 4.56 / 4.55 | loss (noisy) | 1.35 / 1.34 | loss | 7 / 6 |
| hash tiny | vela 6 workers | rust one | 718.9 / 716.9 | 167.2 / 167.3 | 4.30 / 4.29 | loss | 0.72 / 0.72 | win | 7 / 7 |
| map one 16 MiB | vela map | rust memmap2 | 4.96 / 4.94 | 1.18 / 1.19 | 4.19 / 4.15 | loss (noisy) | 3.48 / 3.44 | loss | 2 / 2 |
| search: equal blocks of 20 | vela | C libc | 13.07 / 13.06 | 3.17 / 3.19 | 4.12 / 4.10 | loss | 3.71 / 3.71 | loss | 2 / 3 |
| map one 16 MiB | vela map | blood mmap_ro | 4.96 / 4.94 | 1.28 / 1.27 | 3.86 / 3.90 | loss (noisy) | 3.24 / 3.27 | loss | 2 / 2 |
| search: equal blocks of 20 | vela | rust std | 13.07 / 13.06 | 3.56 / 3.53 | 3.67 / 3.70 | loss | 3.37 / 3.41 | loss | 2 / 3 |
| hash mixed | vela | rust one | 432.8 / 440.6 | 136.1 / 135.2 | 3.18 / 3.26 | loss | 0.35 / 0.36 | win | 7 / 8 |
| copy tiny | vela | rust 6 workers | 2229.6 / 2226.7 | 705.6 / 707.5 | 3.16 / 3.15 | loss | 1.85 / 1.85 | loss | 7 / 7 |
| copy tiny | vela | blood 6 workers | 2229.6 / 2226.7 | 709.7 / 712.6 | 3.14 / 3.12 | loss | 1.84 / 1.83 | loss | 7 / 7 |
| hash tiny | vela | rust 6 workers | 2166.4 / 2171.8 | 692.9 / 692.1 | 3.13 / 3.14 | loss | 1.84 / 1.86 | loss | 7 / 7 |
| hash tiny | vela | blood 6 workers | 2166.4 / 2171.8 | 702.5 / 700.1 | 3.08 / 3.10 | loss | 1.82 / 1.84 | loss | 7 / 7 |
| compress-short-9-200 | vela | blood | 124.32 / 124.33 | 40.97 / 40.93 | 3.03 / 3.04 | loss | 3.01 / 3.01 | loss | 3 / 3 |
| compress-6-random-4m | vela | blood | 7.33 / 7.36 | 2.55 / 2.53 | 2.88 / 2.90 | loss | 2.56 / 2.58 | loss | 3 / 4 |
| count lines 50MB | vela blocks | rust std | 53.43 / 53.41 | 18.59 / 18.57 | 2.87 / 2.88 | loss (noisy) | 2.82 / 2.83 | loss | 3 / 3 |
| compress-short-9-1000 | vela | blood | 50.73 / 50.75 | 17.86 / 17.88 | 2.84 / 2.84 | loss | 2.79 / 2.80 | loss | 3 / 3 |
| gzip -9 binary | vela | libdeflate-gzip | 162.19 / 162.38 | 57.59 / 57.51 | 2.82 / 2.82 | loss | 2.79 / 2.80 | loss | 3 / 3 |
| count lines 1GB | vela blocks | rust std | 1013.9 / 1012.0 | 369.4 / 369.2 | 2.74 / 2.74 | loss (noisy) | 2.74 / 2.74 | loss | 3 / 3 |
| count lines 50MB | vela blocks | blood std | 53.43 / 53.41 | 20.68 / 20.65 | 2.58 / 2.59 | loss (noisy) | 2.54 / 2.55 | loss | 3 / 3 |
| count lines 1GB | vela | blood tuned | 166.87 / 166.74 | 67.65 / 67.60 | 2.47 / 2.47 | loss (noisy) | 2.45 / 2.45 | loss | 3 / 3 |
| count lines 1GB | vela blocks | blood std | 1013.9 / 1012.0 | 415.0 / 415.0 | 2.44 / 2.44 | loss (noisy) | 2.44 / 2.44 | loss | 3 / 3 |
| compress-short-9-4096 | vela | libdeflate | 39.32 / 39.30 | 16.79 / 16.81 | 2.34 / 2.34 | loss | 2.31 / 2.30 | loss | 3 / 2 |
| hash mixed | vela | blood 6 workers | 432.8 / 440.6 | 191.7 / 191.2 | 2.26 / 2.30 | loss | 1.39 / 1.42 | loss | 7 / 8 |
| compress-short-9-1000 | vela | rust-miniz | 50.73 / 50.75 | 22.62 / 22.64 | 2.24 / 2.24 | loss | 2.22 / 2.22 | loss | 3 / 3 |
| count lines 1GB | vela | rust tuned | 166.87 / 166.74 | 74.63 / 74.55 | 2.24 / 2.24 | loss (noisy) | 2.22 / 2.23 | loss | 3 / 3 |
| compress-short-9-200 | vela | rust-miniz | 124.32 / 124.33 | 55.60 / 55.74 | 2.24 / 2.23 | loss | 2.23 / 2.22 | loss | 3 / 3 |
| compress-9-source-4m | vela | blood | 77.48 / 77.48 | 35.00 / 35.01 | 2.21 / 2.21 | loss | 2.20 / 2.20 | loss | 3 / 2 |
| compress-9-mixed-4m | vela | blood | 76.24 / 76.40 | 35.69 / 35.71 | 2.14 / 2.14 | loss | 2.12 / 2.12 | loss | 3 / 2 |
| compress-short-9-4096 | vela | rust-zlibrs | 39.32 / 39.30 | 18.62 / 18.64 | 2.11 / 2.11 | loss | 2.08 / 2.08 | loss | 3 / 2 |
| count lines 50MB | vela | blood tuned | 8.78 / 8.67 | 4.21 / 4.10 | 2.09 / 2.12 | loss (noisy) | 1.95 / 2.00 | loss | 3 / 3 |
| compress-short-9-1000 | vela | libdeflate | 50.73 / 50.75 | 24.54 / 24.61 | 2.07 / 2.06 | loss | 2.05 / 2.05 | loss | 3 / 3 |
| compress-short-9-200 | vela | apple-zlib | 124.32 / 124.33 | 60.83 / 60.91 | 2.04 / 2.04 | loss | 2.04 / 2.03 | loss | 3 / 3 |
| hash mixed | vela | rust 6 workers | 432.8 / 440.6 | 215.7 / 215.7 | 2.01 / 2.04 | loss (noisy) | 0.77 / 0.78 | win | 7 / 8 |
| map one 1 MiB | vela map | rust memmap2 | 4.44 / 4.49 | 2.16 / 2.26 | 2.06 / 1.98 | loss | 2.25 / 2.16 | loss | 2 / 2 |
| gzip -6 binary | vela | libdeflate-gzip | 102.97 / 103.02 | 51.25 / 51.28 | 2.01 / 2.01 | loss | 1.99 / 1.99 | loss | 3 / 3 |
| map one 1 GiB | vela sparse | rust memmap2 | 2.48 / 2.42 | 1.20 / 1.24 | 2.07 / 1.94 | loss (noisy) | 1.82 / 1.69 | loss | 2 / 2 |
| compress-short-6-200 | vela | blood | 81.96 / 81.90 | 40.94 / 40.94 | 2.00 / 2.00 | loss | 1.99 / 1.99 | loss | 3 / 2 |
| map one 1 MiB | vela map | blood mmap_ro | 4.44 / 4.49 | 2.19 / 2.30 | 2.03 / 1.95 | loss | 2.22 / 2.13 | loss | 2 / 2 |
| compress-short-9-4096 | vela | rust-miniz | 39.32 / 39.30 | 20.01 / 20.01 | 1.96 / 1.96 | loss | 1.96 / 1.96 | loss | 3 / 2 |
| count lines 50MB | vela | rust tuned | 8.78 / 8.67 | 4.50 / 4.39 | 1.95 / 1.98 | loss (noisy) | 1.86 / 1.88 | loss | 3 / 3 |
| compress-short-9-1000 | vela | rust-zlibrs | 50.73 / 50.75 | 25.97 / 25.89 | 1.95 / 1.96 | loss | 1.94 / 1.95 | loss | 3 / 3 |
| compress-9-events-4m | vela | blood | 64.50 / 64.46 | 34.05 / 34.04 | 1.89 / 1.89 | loss | 1.88 / 1.88 | loss | 3 / 2 |
| compress-9-log-4m | vela | blood | 68.19 / 67.97 | 36.06 / 36.02 | 1.89 / 1.89 | loss | 1.88 / 1.87 | loss | 3 / 2 |
| compress-short-9-4096 | vela | blood | 39.32 / 39.30 | 20.93 / 20.94 | 1.88 / 1.88 | loss | 1.86 / 1.86 | loss | 3 / 2 |
| compress-short-9-200 | vela | rust-zlibrs | 124.32 / 124.33 | 66.53 / 66.58 | 1.87 / 1.87 | loss | 1.86 / 1.86 | loss | 3 / 3 |
| compress-short-6-4096 | vela | blood | 22.81 / 22.80 | 12.26 / 12.27 | 1.86 / 1.86 | loss | 1.83 / 1.83 | loss | 3 / 3 |
| map line 1 GiB | vela sparse | rust memmap2 willneed | 70.03 / 70.03 | 38.22 / 37.61 | 1.83 / 1.86 | loss | 1.86 / 1.89 | loss | 2 / 2 |
| compress-9-events-4m | vela | rust-zlibrs | 64.50 / 64.46 | 35.44 / 35.46 | 1.82 / 1.82 | loss | 1.81 / 1.81 | loss | 3 / 2 |
| compress-short-6-1000 | vela | blood | 31.05 / 31.02 | 17.86 / 17.86 | 1.74 / 1.74 | loss | 1.72 / 1.72 | loss | 3 / 2 |
| map line 256 MiB | vela sparse | rust memmap2 willneed | 17.55 / 17.64 | 10.20 / 10.19 | 1.72 / 1.73 | loss | 1.78 / 1.79 | loss | 3 / 2 |
| hash mixed | vela 6 workers | rust one | 229.7 / 238.2 | 136.1 / 135.2 | 1.69 / 1.76 | loss | 0.35 / 0.36 | win | 7 / 8 |
| search: runs, 101 bytes | vela | rust memchr | 4.23 / 4.27 | 2.47 / 2.49 | 1.71 / 1.71 | loss | 1.59 / 1.61 | loss | 2 / 3 |
| compress-short-1-200 | vela | rust-zlibrs | 60.80 / 60.64 | 35.48 / 35.79 | 1.71 / 1.69 | loss | 1.71 / 1.69 | loss | 3 / 2 |
| compress-short-6-4096 | vela | libdeflate | 22.81 / 22.80 | 13.51 / 13.52 | 1.69 / 1.69 | loss | 1.67 / 1.67 | loss | 3 / 3 |
| gzip -1 source | vela | libdeflate-gzip | 28.28 / 28.23 | 16.79 / 16.73 | 1.68 / 1.69 | loss | 1.66 / 1.67 | loss | 3 / 3 |
| gzip -9 source | vela | rust | 218.3 / 218.4 | 129.6 / 129.6 | 1.69 / 1.68 | loss | 1.68 / 1.68 | loss | 3 / 3 |
| compress-short-9-1000 | vela | apple-zlib | 50.73 / 50.75 | 30.51 / 30.48 | 1.66 / 1.67 | loss | 1.65 / 1.66 | loss | 3 / 3 |
| gzip -9 log | vela | rust | 252.6 / 252.5 | 152.9 / 152.9 | 1.65 / 1.65 | loss | 1.65 / 1.65 | loss | 4 / 2 |
| compress-9-log-4m | vela | rust-zlibrs | 68.19 / 67.97 | 41.29 / 41.32 | 1.65 / 1.64 | loss | 1.64 / 1.64 | loss | 3 / 2 |
| compress-6-events-4m | vela | blood | 24.35 / 24.42 | 15.01 / 15.02 | 1.62 / 1.63 | loss | 1.61 / 1.61 | loss | 3 / 4 |
| search: blocks of 64 | vela | rust memchr | 8.42 / 8.48 | 5.17 / 5.24 | 1.63 / 1.62 | loss | 1.57 / 1.57 | loss | 2 / 3 |
| search: almost runs, 201 bytes | vela | rust memchr | 3.19 / 3.18 | 1.98 / 1.96 | 1.61 / 1.63 | loss | 1.51 / 1.52 | loss | 2 / 3 |
| map line 16 MiB | vela sparse | rust memmap2 willneed | 9.12 / 9.21 | 5.74 / 5.73 | 1.59 / 1.61 | loss | 1.56 / 1.57 | loss | 3 / 2 |
| hash few | vela | rust one | 2.13 / 2.08 | 1.33 / 1.31 | 1.61 / 1.58 | loss | 1.62 / 1.62 | loss | 7 / 7 |
| compress-short-1-4096 | vela | blood | 9.02 / 9.03 | 5.69 / 5.68 | 1.59 / 1.59 | loss | 1.55 / 1.56 | loss | 3 / 2 |
| map sum 256 MiB | vela sparse | rust memmap2 willneed | 17.51 / 17.50 | 11.20 / 11.12 | 1.56 / 1.57 | loss | 1.63 / 1.64 | loss | 2 / 2 |
| compress-short-1-1000 | vela | rust-zlibrs | 16.35 / 16.36 | 10.60 / 10.60 | 1.54 / 1.54 | loss | 1.52 / 1.52 | loss | 3 / 2 |
| compress-9-source-4m | vela | libdeflate | 77.48 / 77.48 | 50.34 / 50.35 | 1.54 / 1.54 | loss | 1.53 / 1.53 | loss | 3 / 2 |
| compress-short-6-4096 | vela | rust-zlibrs | 22.81 / 22.80 | 14.93 / 14.94 | 1.53 / 1.53 | loss | 1.51 / 1.51 | loss | 3 / 3 |
| compress-short-9-4096 | vela | apple-zlib | 39.32 / 39.30 | 25.90 / 25.94 | 1.52 / 1.52 | loss | 1.51 / 1.51 | loss | 3 / 2 |
| compress-short-9-200 | vela | libdeflate | 124.32 / 124.33 | 82.24 / 81.83 | 1.51 / 1.52 | loss | 1.51 / 1.52 | loss | 3 / 3 |
| compress-6-source-4m | vela | blood | 28.16 / 28.25 | 18.61 / 18.64 | 1.51 / 1.52 | loss | 1.50 / 1.50 | loss | 3 / 3 |
| sum column | vela | rust | 12.71 / 12.70 | 8.45 / 8.41 | 1.50 / 1.51 | loss | 1.50 / 1.50 | loss | 5 / 3 |
| compress-9-mixed-4m | vela | libdeflate | 76.24 / 76.40 | 50.87 / 50.85 | 1.50 / 1.50 | loss | 1.49 / 1.50 | loss | 3 / 2 |
| copy large | vela | blood windows | 96.45 / 96.98 | 64.80 / 65.26 | 1.49 / 1.49 | loss (noisy) | 3.08 / 3.08 | loss | 7 / 6 |
| compress-short-1-200 | vela | blood | 60.80 / 60.64 | 40.95 / 40.95 | 1.48 / 1.48 | loss | 1.48 / 1.48 | loss | 3 / 2 |
| compress-6-mixed-4m | vela | blood | 27.94 / 27.93 | 18.88 / 18.87 | 1.48 / 1.48 | loss | 1.47 / 1.47 | loss | 3 / 4 |
| compress-short-6-200 | vela | rust-miniz | 81.96 / 81.90 | 55.64 / 55.75 | 1.47 / 1.47 | loss | 1.47 / 1.47 | loss | 3 / 2 |
| gzip -1 source | vela | rust | 28.28 / 28.23 | 19.31 / 19.25 | 1.46 / 1.47 | loss | 1.46 / 1.46 | loss | 3 / 3 |
| compress-6-events-4m | vela | libdeflate | 24.35 / 24.42 | 16.79 / 16.80 | 1.45 / 1.45 | loss | 1.44 / 1.44 | loss | 3 / 4 |
| compress-short-1-4096 | vela | rust-zlibrs | 9.02 / 9.03 | 6.26 / 6.29 | 1.44 / 1.44 | loss | 1.42 / 1.42 | loss | 3 / 2 |
| compress-9-source-4m | vela | rust-zlibrs | 77.48 / 77.48 | 53.83 / 53.84 | 1.44 / 1.44 | loss | 1.44 / 1.44 | loss | 3 / 2 |
| compress-6-log-4m | vela | blood | 24.49 / 24.44 | 17.16 / 17.17 | 1.43 / 1.42 | loss | 1.42 / 1.41 | loss | 3 / 3 |
| map line 1 MiB | vela sparse | rust memmap2 willneed | 6.99 / 6.96 | 4.95 / 4.88 | 1.41 / 1.43 | loss | 1.55 / 1.56 | loss | 2 / 2 |
| map line 16 MiB | vela map | rust memmap2 willneed | 8.18 / 8.05 | 5.74 / 5.73 | 1.43 / 1.40 | loss | 1.41 / 1.38 | loss | 3 / 2 |
| gzip -6 source | vela | libdeflate-gzip | 83.97 / 84.05 | 59.53 / 59.46 | 1.41 / 1.41 | loss | 1.41 / 1.41 | loss | 3 / 3 |
| compress-short-1-200 | vela | rust-miniz | 60.80 / 60.64 | 43.23 / 43.23 | 1.41 / 1.40 | loss | 1.40 / 1.40 | loss | 3 / 2 |
| compress-9-mixed-4m | vela | rust-zlibrs | 76.24 / 76.40 | 54.52 / 54.54 | 1.40 / 1.40 | loss | 1.39 / 1.40 | loss | 3 / 2 |
| compress-9-macho-4m | vela | libdeflate | 59.05 / 59.00 | 42.71 / 42.69 | 1.38 / 1.38 | loss | 1.38 / 1.38 | loss | 3 / 2 |
| copy large | vela | rust windows | 96.45 / 96.98 | 69.63 / 70.53 | 1.39 / 1.38 | loss (noisy) | 2.91 / 2.93 | loss | 7 / 6 |
| map line 1 MiB | vela sparse | rust 1 MiB stream | 6.99 / 6.96 | 5.06 / 5.07 | 1.38 / 1.37 | loss | 1.51 / 1.50 | loss | 2 / 2 |
| compress-short-6-1000 | vela | rust-miniz | 31.05 / 31.02 | 22.54 / 22.56 | 1.38 / 1.38 | loss | 1.37 / 1.37 | loss | 3 / 2 |
| map line 1 MiB | vela sparse | blood Fs.read | 6.99 / 6.96 | 5.08 / 5.06 | 1.38 / 1.37 | loss | 1.51 / 1.50 | loss | 2 / 2 |
| map page 1 GiB | vela sparse | rust memmap2 willneed | 36.24 / 34.87 | 26.24 / 25.69 | 1.38 / 1.36 | loss (noisy) | 1.47 / 1.43 | loss | 2 / 2 |
| map page 16 MiB | vela sparse | rust memmap2 willneed | 5.83 / 5.81 | 4.29 / 4.24 | 1.36 / 1.37 | loss | 1.35 / 1.36 | loss | 2 / 2 |
| map line 1 MiB | vela sparse | rust fs::read | 6.99 / 6.96 | 5.11 / 5.10 | 1.37 / 1.36 | loss | 1.50 / 1.49 | loss | 2 / 2 |
| map line 16 MiB | vela sparse | blood mmap_ro | 9.12 / 9.21 | 6.73 / 6.71 | 1.36 / 1.37 | loss | 1.35 / 1.36 | loss | 3 / 2 |
| map line 16 MiB | vela sparse | rust 1 MiB stream | 9.12 / 9.21 | 6.74 / 6.81 | 1.35 / 1.35 | loss | 1.34 / 1.34 | loss | 3 / 2 |
| map line 256 KiB | vela map | blood Fs.read | 6.16 / 6.23 | 4.57 / 4.61 | 1.35 / 1.35 | loss | 1.33 / 1.33 | loss | 2 / 2 |
| compress-short-6-200 | vela | apple-zlib | 81.96 / 81.90 | 60.80 / 60.73 | 1.35 / 1.35 | loss | 1.35 / 1.35 | loss | 3 / 2 |
| map line 256 KiB | vela sparse | blood Fs.read | 6.16 / 6.18 | 4.57 / 4.61 | 1.35 / 1.34 | loss | 1.33 / 1.32 | loss | 2 / 2 |
| map line 256 KiB | vela map | rust 1 MiB stream | 6.16 / 6.23 | 4.59 / 4.64 | 1.34 / 1.34 | loss | 1.32 / 1.32 | loss | 2 / 2 |
| map page 256 MiB | vela sparse | rust memmap2 willneed | 9.12 / 9.24 | 6.61 / 7.11 | 1.38 / 1.30 | loss (noisy) | 1.38 / 1.31 | loss | 2 / 2 |
| map line 256 KiB | vela sparse | rust 1 MiB stream | 6.16 / 6.18 | 4.59 / 4.64 | 1.34 / 1.33 | loss | 1.32 / 1.31 | loss | 2 / 2 |
| map line 256 KiB | vela map | rust fs::read | 6.16 / 6.23 | 4.63 / 4.66 | 1.33 / 1.34 | loss | 1.31 / 1.32 | loss | 2 / 2 |
| map line 256 KiB | vela sparse | rust fs::read | 6.16 / 6.18 | 4.63 / 4.66 | 1.33 / 1.33 | loss | 1.31 / 1.31 | loss | 2 / 2 |
| map line 1 MiB | vela map | rust memmap2 willneed | 6.53 / 6.53 | 4.95 / 4.88 | 1.32 / 1.34 | loss | 1.48 / 1.48 | loss | 2 / 2 |
| gzip -6 binary | vela | rust | 102.97 / 103.02 | 78.04 / 77.85 | 1.32 / 1.32 | loss | 1.32 / 1.32 | loss | 3 / 3 |
| map line 1 MiB | vela sparse | blood mmap_ro | 6.99 / 6.96 | 5.31 / 5.26 | 1.32 / 1.32 | loss | 1.45 / 1.45 | loss | 2 / 2 |
| compress-short-6-1000 | vela | libdeflate | 31.05 / 31.02 | 23.55 / 23.64 | 1.32 / 1.31 | loss | 1.31 / 1.31 | loss | 3 / 2 |
| scale tiny 4 | vela | rust rayon | 348.1 / 348.2 | 264.9 / 267.8 | 1.31 / 1.30 | loss | 1.25 / 1.23 | loss | 6 / 6 |
| count lines 50MB | vela blocks | wc -l | 53.43 / 53.41 | 40.92 / 40.83 | 1.31 / 1.31 | loss (noisy) | 1.31 / 1.31 | loss | 3 / 3 |
| compress-9-macho-4m | vela | blood | 59.05 / 59.00 | 45.19 / 45.18 | 1.31 / 1.31 | loss | 1.30 / 1.30 | loss | 3 / 2 |
| map line 256 KiB | vela map | rust memmap2 willneed | 6.16 / 6.23 | 4.73 / 4.78 | 1.30 / 1.30 | loss | 1.29 / 1.29 | loss | 2 / 2 |
| scale tiny 4 | vela | blood pool | 348.1 / 348.2 | 267.9 / 268.1 | 1.30 / 1.30 | loss | 1.24 / 1.24 | loss | 6 / 6 |
| map line 256 KiB | vela sparse | rust memmap2 willneed | 6.16 / 6.18 | 4.73 / 4.78 | 1.30 / 1.29 | loss | 1.29 / 1.28 | loss | 2 / 2 |
| compress-1-events-4m | vela | blood | 7.16 / 7.18 | 5.53 / 5.54 | 1.30 / 1.30 | loss | 1.28 / 1.28 | loss | 2 / 3 |
| inflate-6-message16k | vela | blood | 10.49 / 10.49 | 8.11 / 8.09 | 1.29 / 1.30 | loss | 1.28 / 1.28 | loss | 2 / 6 |
| search source | vela | rust | 50.99 / 50.61 | 39.41 / 39.33 | 1.29 / 1.29 | loss | 1.29 / 1.28 | loss | 5 / 3 |
| map line 1 MiB | vela map | rust 1 MiB stream | 6.53 / 6.53 | 5.06 / 5.07 | 1.29 / 1.29 | loss | 1.44 / 1.43 | loss | 2 / 2 |
| map line 1 MiB | vela map | blood Fs.read | 6.53 / 6.53 | 5.08 / 5.06 | 1.29 / 1.29 | loss | 1.44 / 1.43 | loss | 2 / 2 |
| copy large | vela | blood pool | 96.45 / 96.98 | 75.80 / 75.10 | 1.27 / 1.29 | loss (noisy) | 2.44 / 2.48 | loss | 7 / 6 |
| compress-9-table-4m | vela | blood | 60.23 / 60.23 | 47.00 / 47.02 | 1.28 / 1.28 | loss | 1.28 / 1.28 | loss | 4 / 2 |
| map line 1 MiB | vela map | rust fs::read | 6.53 / 6.53 | 5.11 / 5.10 | 1.28 / 1.28 | loss | 1.43 / 1.42 | loss | 2 / 2 |
| inflate-6-message16k | vela | libdeflate | 10.49 / 10.49 | 8.22 / 8.25 | 1.28 / 1.27 | loss | 1.27 / 1.26 | loss | 2 / 6 |
| map line 256 KiB | vela map | blood mmap_ro | 6.16 / 6.23 | 4.86 / 4.90 | 1.27 / 1.27 | loss | 1.26 / 1.26 | loss | 2 / 2 |
| sum column | vela | blood tuned | 57.31 / 57.27 | 45.08 / 45.14 | 1.27 / 1.27 | loss | 1.27 / 1.27 | loss | 3 / 2 |
| search source | vela | blood | 50.99 / 50.61 | 40.12 / 40.12 | 1.27 / 1.26 | loss | 1.27 / 1.26 | loss | 5 / 3 |
| map line 256 KiB | vela sparse | blood mmap_ro | 6.16 / 6.18 | 4.86 / 4.90 | 1.27 / 1.26 | loss | 1.26 / 1.25 | loss | 2 / 2 |
| compress-short-6-1000 | vela | rust-zlibrs | 31.05 / 31.02 | 24.69 / 24.75 | 1.26 / 1.25 | loss | 1.25 / 1.25 | loss | 3 / 2 |
| compress-6-source-4m | vela | libdeflate | 28.16 / 28.25 | 22.45 / 22.50 | 1.25 / 1.26 | loss | 1.25 / 1.25 | loss | 3 / 3 |
| sum column | vela | rust tuned | 57.31 / 57.27 | 46.07 / 46.00 | 1.24 / 1.24 | loss | 1.24 / 1.24 | loss | 3 / 2 |
| search: blocks of 256 | vela | rust memchr | 6.83 / 6.87 | 5.50 / 5.54 | 1.24 / 1.24 | loss | 1.22 / 1.22 | loss | 2 / 3 |
| scale mixed 4 | vela | rust rayon | 183.1 / 183.4 | 147.7 / 147.9 | 1.24 / 1.24 | loss | 0.87 / 0.87 | win | 7 / 3 |
| map line 1 MiB | vela map | blood mmap_ro | 6.53 / 6.53 | 5.31 / 5.26 | 1.23 / 1.24 | loss | 1.38 / 1.38 | loss | 2 / 2 |
| compress-1-log-4m | vela | blood | 8.72 / 8.73 | 7.07 / 7.08 | 1.23 / 1.23 | loss | 1.22 / 1.22 | loss | 2 / 3 |
| map page 1 MiB | vela sparse | rust memmap2 willneed | 4.86 / 4.89 | 3.95 / 3.97 | 1.23 / 1.23 | loss | 1.41 / 1.41 | loss | 2 / 2 |
| scale mixed 6 | vela | blood pool | 240.3 / 240.7 | 195.5 / 195.7 | 1.23 / 1.23 | loss (noisy) | 1.37 / 1.28 | loss | 6 / 3 |
| hash mixed | vela 6 workers | blood 6 workers | 229.7 / 238.2 | 191.7 / 191.2 | 1.20 / 1.25 | loss | 1.38 / 1.39 | loss | 7 / 8 |
| inflate-1-random | vela | apple-zlib | 2.66 / 2.60 | 2.18 / 2.13 | 1.22 / 1.22 | loss | 1.20 / 1.20 | loss | 2 / 4 |
| inflate-1-random | vela | libdeflate | 2.66 / 2.60 | 2.19 / 2.12 | 1.21 / 1.23 | loss | 1.19 / 1.20 | loss | 2 / 4 |
| inflate-6-random | vela | apple-zlib | 2.61 / 2.59 | 2.17 / 2.12 | 1.20 / 1.22 | loss | 1.19 / 1.21 | loss | 2 / 4 |
| inflate-9-random | vela | apple-zlib | 2.62 / 2.57 | 2.15 / 2.13 | 1.22 / 1.21 | loss | 1.20 / 1.19 | loss | 2 / 4 |
| map line 16 MiB | vela map | blood mmap_ro | 8.18 / 8.05 | 6.73 / 6.71 | 1.22 / 1.20 | loss | 1.22 / 1.20 | loss | 3 / 2 |
| scale mixed 4 | vela | blood pool | 183.1 / 183.4 | 152.0 / 152.0 | 1.20 / 1.21 | loss | 1.26 / 1.26 | loss | 7 / 3 |
| compress-1-source-4m | vela | blood | 10.02 / 10.02 | 8.32 / 8.31 | 1.20 / 1.21 | loss | 1.18 / 1.18 | loss | 2 / 3 |
| inflate-9-random | vela | libdeflate | 2.62 / 2.57 | 2.17 / 2.14 | 1.21 / 1.20 | loss | 1.19 / 1.19 | loss | 2 / 4 |
| compress-6-mixed-4m | vela | libdeflate | 27.94 / 27.93 | 23.20 / 23.17 | 1.20 / 1.21 | loss | 1.20 / 1.20 | loss | 3 / 4 |
| copy large | vela one | rust one | 25.52 / 25.49 | 21.16 / 21.31 | 1.21 / 1.20 | loss | 1.20 / 1.19 | loss | 7 / 6 |
| inflate-6-random | vela | libdeflate | 2.61 / 2.59 | 2.18 / 2.15 | 1.20 / 1.20 | loss | 1.16 / 1.20 | loss | 2 / 4 |
| map line 16 MiB | vela map | rust 1 MiB stream | 8.18 / 8.05 | 6.74 / 6.81 | 1.21 / 1.18 | loss | 1.21 / 1.18 | loss | 3 / 2 |
| copy large | vela | rust rayon | 96.45 / 96.98 | 81.29 / 80.67 | 1.19 / 1.20 | loss (noisy) | 2.38 / 2.38 | loss | 7 / 6 |
| scale mixed 1 | vela | rust rayon | 157.1 / 157.2 | 132.1 / 132.3 | 1.19 / 1.19 | loss | 1.19 / 1.19 | loss | 7 / 4 |
| compress-short-1-4096 | vela | libdeflate | 9.02 / 9.03 | 7.59 / 7.61 | 1.19 / 1.19 | loss | 1.18 / 1.18 | loss | 3 / 2 |
| map one 16 MiB | vela map | rust memmap2 willneed | 4.96 / 4.94 | 4.16 / 4.18 | 1.19 / 1.18 | loss | 1.19 / 1.19 | loss | 2 / 2 |
| compress-1-mixed-4m | vela | blood | 10.05 / 10.05 | 8.47 / 8.46 | 1.19 / 1.19 | loss | 1.18 / 1.18 | loss | 3 / 3 |
| scale mixed 1 | vela | blood pool | 157.1 / 157.2 | 132.2 / 132.5 | 1.19 / 1.19 | loss | 1.19 / 1.18 | loss | 7 / 4 |
| map page 16 MiB | vela map | rust memmap2 willneed | 5.01 / 5.10 | 4.29 / 4.24 | 1.17 / 1.20 | loss | 1.17 / 1.20 | loss | 2 / 2 |
| count lines 1GB | vela blocks | wc -l | 1013.9 / 1012.0 | 854.4 / 854.3 | 1.19 / 1.18 | loss (noisy) | 1.19 / 1.18 | loss | 3 / 3 |
| hash mixed | vela one | rust one | 160.4 / 160.7 | 136.1 / 135.2 | 1.18 / 1.19 | loss | 1.18 / 1.19 | loss | 7 / 8 |
| walk folder | vela_walk | bgrep_files | 6.79 / 6.77 | 5.73 / 5.75 | 1.18 / 1.18 | loss | 1.17 / 1.16 | loss | 2 / 3 |
| compress-6-macho-4m | vela | blood | 26.11 / 26.11 | 22.19 / 22.16 | 1.18 / 1.18 | loss | 1.17 / 1.17 | loss | 3 / 4 |
| compress-short-6-4096 | vela | rust-miniz | 22.81 / 22.80 | 19.37 / 19.38 | 1.18 / 1.18 | loss | 1.17 / 1.18 | loss | 3 / 3 |
| map line 64 KiB | vela sparse | rust 1 MiB stream | 6.87 / 6.90 | 5.85 / 5.87 | 1.17 / 1.17 | loss | 1.18 / 1.18 | loss | 2 / 2 |
| map line 64 KiB | vela map | rust 1 MiB stream | 6.88 / 6.88 | 5.85 / 5.87 | 1.18 / 1.17 | loss | 1.17 / 1.17 | loss | 2 / 2 |
| inflate-1-log | vela | blood | 21.87 / 21.87 | 18.70 / 18.72 | 1.17 / 1.17 | loss | 1.17 / 1.16 | loss | 3 / 3 |
| gzip -9 binary | vela | rust | 162.2 / 162.4 | 138.8 / 138.9 | 1.17 / 1.17 | loss | 1.17 / 1.17 | loss | 3 / 3 |
| walk folder | vela_files | bgrep_files | 6.71 / 6.69 | 5.73 / 5.75 | 1.17 / 1.16 | loss | 1.16 / 1.16 | loss | 2 / 3 |
| compress-1-macho-4m | vela | blood | 15.28 / 15.29 | 13.12 / 13.10 | 1.16 / 1.17 | loss | 1.16 / 1.16 | loss | 3 / 3 |
| map line 64 KiB | vela sparse | blood Fs.read | 6.87 / 6.90 | 5.91 / 5.92 | 1.16 / 1.17 | loss | 1.17 / 1.17 | loss | 2 / 2 |
| map line 64 KiB | vela map | blood Fs.read | 6.88 / 6.88 | 5.91 / 5.92 | 1.16 / 1.16 | loss | 1.17 / 1.16 | loss | 2 / 2 |
| map line 64 KiB | vela sparse | rust fs::read | 6.87 / 6.90 | 5.91 / 5.94 | 1.16 / 1.16 | loss | 1.16 / 1.16 | loss | 2 / 2 |
| map line 64 KiB | vela map | rust fs::read | 6.88 / 6.88 | 5.91 / 5.94 | 1.16 / 1.16 | loss | 1.16 / 1.16 | loss | 2 / 2 |
| map line 1 GiB | vela sparse | rust 1 MiB stream | 70.03 / 70.03 | 60.38 / 60.26 | 1.16 / 1.16 | loss | 1.19 / 1.19 | loss | 2 / 2 |
| gunzip binary | vela | libdeflate-gzip | 9.72 / 9.71 | 8.38 / 8.36 | 1.16 / 1.16 | loss | 1.18 / 1.18 | loss | 3 / 3 |
| map page 1 MiB | vela sparse | rust 1 MiB stream | 4.86 / 4.89 | 4.19 / 4.22 | 1.16 / 1.16 | loss | 1.34 / 1.33 | loss | 2 / 2 |
| map line 1 GiB | vela map | rust memmap2 willneed | 43.75 / 43.76 | 38.22 / 37.61 | 1.14 / 1.16 | loss (noisy) | 1.23 / 1.25 | loss | 2 / 2 |
| map page 1 MiB | vela sparse | blood Fs.read | 4.86 / 4.89 | 4.23 / 4.25 | 1.15 / 1.15 | loss | 1.32 / 1.32 | loss | 2 / 2 |
| walk folder | vela_walk | rust_readdir | 6.79 / 6.77 | 5.87 / 5.96 | 1.16 / 1.14 | loss | 1.15 / 1.13 | loss | 2 / 3 |
| map page 1 MiB | vela sparse | rust fs::read | 4.86 / 4.89 | 4.24 / 4.27 | 1.15 / 1.15 | loss | 1.32 / 1.32 | loss | 2 / 2 |
| compress-6-events-4m | vela | rust-zlibrs | 24.35 / 24.42 | 21.35 / 21.31 | 1.14 / 1.15 | loss | 1.14 / 1.14 | loss | 3 / 4 |
| gunzip source | vela | libdeflate-gzip | 7.17 / 7.07 | 6.28 / 6.20 | 1.14 / 1.14 | loss | 1.17 / 1.17 | loss | 3 / 3 |
| inflate-1-table | vela | blood | 26.14 / 26.08 | 22.94 / 22.94 | 1.14 / 1.14 | loss | 1.14 / 1.14 | loss | 3 / 3 |
| inflate-1-macho | vela | blood | 76.90 / 76.76 | 67.61 / 67.56 | 1.14 / 1.14 | loss | 1.14 / 1.13 | loss | 2 / 3 |
| walk folder | vela_files | rust_readdir | 6.71 / 6.69 | 5.87 / 5.96 | 1.14 / 1.12 | loss | 1.14 / 1.12 | loss | 2 / 3 |
| inflate-1-random | vela | rust-miniz | 2.66 / 2.60 | 2.36 / 2.29 | 1.13 / 1.13 | loss | 1.12 / 1.12 | loss | 2 / 4 |
| compress-6-log-4m | vela | libdeflate | 24.49 / 24.44 | 21.65 / 21.69 | 1.13 / 1.13 | loss | 1.13 / 1.12 | loss | 3 / 3 |
| compress-short-1-1000 | vela | rust-miniz | 16.35 / 16.36 | 14.52 / 14.54 | 1.13 / 1.13 | loss | 1.12 / 1.12 | loss | 3 / 2 |
| inflate-1-random | vela | rust-zlibrs | 2.66 / 2.60 | 2.35 / 2.33 | 1.13 / 1.12 | loss | 1.12 / 1.11 | loss | 2 / 4 |
| inflate-6-table | vela | blood | 24.40 / 24.42 | 21.75 / 21.74 | 1.12 / 1.12 | loss | 1.12 / 1.12 | loss | 3 / 3 |
| map page 1 MiB | vela map | rust memmap2 willneed | 4.42 / 4.46 | 3.95 / 3.97 | 1.12 / 1.12 | loss | 1.31 / 1.31 | loss | 2 / 2 |
| inflate-1-random | vela | blood | 2.66 / 2.60 | 2.38 / 2.32 | 1.12 / 1.12 | loss | 1.11 / 1.12 | loss | 2 / 4 |
| map line 256 MiB | vela map | rust memmap2 willneed | 11.38 / 11.48 | 10.20 / 10.19 | 1.12 / 1.13 | loss (noisy) | 1.16 / 1.17 | loss | 3 / 2 |
| startup | vela | c | 0.84 / 0.81 | 0.75 / 0.72 | 1.12 / 1.12 | loss | 1.11 / 1.10 | loss | 6 / 3 |
| map one 1 MiB | vela map | rust memmap2 willneed | 4.44 / 4.49 | 3.94 / 4.03 | 1.13 / 1.11 | loss | 1.32 / 1.30 | loss | 2 / 2 |
| search: every line, 1 byte | vela | C libc | 7.64 / 7.68 | 6.80 / 6.88 | 1.12 / 1.12 | loss | 1.11 / 1.11 | loss | 2 / 3 |
| walk compiler | vela_walk | rust_readdir | 4.78 / 4.83 | 4.29 / 4.30 | 1.11 / 1.12 | loss | 1.11 / 1.12 | loss | 2 / 3 |
| inflate-6-random | vela | rust-miniz | 2.61 / 2.59 | 2.34 / 2.31 | 1.12 / 1.12 | loss | 1.11 / 1.12 | loss | 2 / 4 |
| inflate-9-random | vela | rust-miniz | 2.62 / 2.57 | 2.35 / 2.32 | 1.12 / 1.11 | loss | 1.11 / 1.10 | loss | 2 / 4 |
| search: one common byte | vela | blood | 11.17 / 11.14 | 10.02 / 10.02 | 1.11 / 1.11 | loss | 1.12 / 1.12 | loss | 2 / 2 |
| scale mixed 6 | vela | rust rayon | 240.3 / 240.7 | 216.7 / 216.3 | 1.11 / 1.11 | undecided | 0.77 / 0.77 | win | 6 / 3 |
| inflate-9-macho | vela | blood | 64.67 / 64.60 | 58.26 / 58.24 | 1.11 / 1.11 | loss | 1.11 / 1.11 | loss | 2 / 4 |
| map line 256 MiB | vela sparse | rust 1 MiB stream | 17.55 / 17.64 | 15.82 / 15.93 | 1.11 / 1.11 | loss | 1.17 / 1.16 | loss | 3 / 2 |
| inflate-6-macho | vela | blood | 64.18 / 64.16 | 57.94 / 57.87 | 1.11 / 1.11 | loss | 1.11 / 1.11 | loss | 2 / 3 |
| walk compiler | vela_files | rust_readdir | 4.75 / 4.76 | 4.29 / 4.30 | 1.11 / 1.11 | loss | 1.10 / 1.10 | loss | 2 / 3 |
| inflate-9-table | vela | blood | 23.86 / 23.85 | 21.54 / 21.56 | 1.11 / 1.11 | loss | 1.11 / 1.10 | loss | 2 / 3 |
| gzip -6 log | vela | libdeflate-gzip | 89.07 / 89.14 | 80.66 / 80.67 | 1.10 / 1.10 | loss | 1.10 / 1.10 | loss | 4 / 3 |
| inflate-6-random | vela | blood | 2.61 / 2.59 | 2.38 / 2.32 | 1.10 / 1.11 | loss | 1.10 / 1.12 | loss | 2 / 4 |
| inflate-6-random | vela | rust-zlibrs | 2.61 / 2.59 | 2.37 / 2.33 | 1.10 / 1.11 | loss | 1.09 / 1.11 | loss | 2 / 4 |
| inflate-9-random | vela | rust-zlibrs | 2.62 / 2.57 | 2.36 / 2.35 | 1.11 / 1.10 | loss | 1.11 / 1.10 | loss | 2 / 4 |
| inflate-9-random | vela | blood | 2.62 / 2.57 | 2.38 / 2.34 | 1.10 / 1.10 | loss | 1.11 / 1.10 | loss | 2 / 4 |
| map page 1 MiB | vela sparse | rust memmap2 | 4.86 / 4.89 | 4.42 / 4.44 | 1.10 / 1.10 | loss | 1.27 / 1.27 | loss | 2 / 2 |
| search: every line, 1 byte | vela | blood | 7.64 / 7.68 | 6.95 / 7.01 | 1.10 / 1.10 | loss | 1.09 / 1.09 | loss | 2 / 3 |
| search source | vela | ripgrep | 50.99 / 50.61 | 46.32 / 46.30 | 1.10 / 1.09 | loss | 1.10 / 1.09 | loss | 5 / 3 |
| search: short word | vela | rust memchr | 5.90 / 5.90 | 5.37 / 5.40 | 1.10 / 1.09 | loss | 1.10 / 1.09 | loss | 2 / 2 |
| compress-short-6-200 | vela | rust-zlibrs | 81.96 / 81.90 | 74.89 / 74.97 | 1.09 / 1.09 | loss | 1.09 / 1.09 | loss | 3 / 2 |
| inflate-1-mixed | vela | blood | 37.36 / 37.35 | 34.18 / 34.20 | 1.09 / 1.09 | loss | 1.09 / 1.09 | loss | 2 / 4 |
| map line 1 GiB | vela sparse | blood mmap_ro | 70.03 / 70.03 | 64.19 / 64.03 | 1.09 / 1.09 | loss | 1.12 / 1.12 | loss | 2 / 2 |
| walk compiler | vela_walk | bgrep_files | 4.78 / 4.83 | 4.41 / 4.40 | 1.08 / 1.10 | loss | 1.08 / 1.09 | loss | 2 / 3 |
| regex matches anchored | vela | ripgrep | 12.26 / 12.27 | 11.20 / 11.28 | 1.09 / 1.09 | loss | 1.09 / 1.08 | loss | 2 / 2 |
| search: equal blocks of 4000 | vela | blood | 3.53 / 3.50 | 3.23 / 3.23 | 1.09 / 1.08 | loss | 1.09 / 1.09 | loss | 2 / 3 |
| regex matches common alternation | vela | blood | 9.85 / 10.02 | 9.13 / 9.16 | 1.08 / 1.09 | loss | 1.06 / 1.06 | loss | 2 / 3 |
| map page 1 MiB | vela sparse | blood mmap_ro | 4.86 / 4.89 | 4.47 / 4.52 | 1.09 / 1.08 | loss | 1.26 / 1.25 | loss | 2 / 2 |
| inflate-9-source | vela | blood | 25.60 / 25.56 | 23.64 / 23.67 | 1.08 / 1.08 | loss | 1.08 / 1.08 | loss | 3 / 3 |
| walk compiler | vela_files | bgrep_files | 4.75 / 4.76 | 4.41 / 4.40 | 1.08 / 1.08 | loss | 1.08 / 1.07 | loss | 2 / 3 |
| map line 64 KiB | vela sparse | blood mmap_ro | 6.87 / 6.90 | 6.39 / 6.37 | 1.07 / 1.08 | loss | 1.08 / 1.09 | loss | 2 / 2 |
| gzip -1 log | vela | libdeflate-gzip | 30.55 / 30.50 | 28.32 / 28.31 | 1.08 / 1.08 | loss | 1.08 / 1.08 | loss | 4 / 2 |
| map line 64 KiB | vela sparse | rust memmap2 willneed | 6.87 / 6.90 | 6.37 / 6.40 | 1.08 / 1.08 | loss | 1.09 / 1.09 | loss | 2 / 2 |
| map line 64 KiB | vela map | blood mmap_ro | 6.88 / 6.88 | 6.39 / 6.37 | 1.08 / 1.08 | loss | 1.08 / 1.09 | loss | 2 / 2 |
| inflate-6-mixed | vela | blood | 33.05 / 33.02 | 30.67 / 30.63 | 1.08 / 1.08 | loss | 1.08 / 1.08 | loss | 2 / 4 |
| search: contains, no match | vela | rust memchr | 6.89 / 6.83 | 6.37 / 6.36 | 1.08 / 1.07 | loss | 1.09 / 1.08 | loss | 2 / 3 |
| map line 64 KiB | vela map | rust memmap2 willneed | 6.88 / 6.88 | 6.37 / 6.40 | 1.08 / 1.08 | loss | 1.09 / 1.08 | loss | 2 / 2 |
| gunzip log | vela | libdeflate-gzip | 8.75 / 8.73 | 8.13 / 8.12 | 1.08 / 1.08 | loss | 1.10 / 1.10 | loss | 4 / 2 |
| sum column | vela blocks | blood tuned | 48.46 / 48.42 | 45.08 / 45.14 | 1.07 / 1.07 | loss | 1.07 / 1.07 | loss | 3 / 2 |
| inflate-6-source | vela | blood | 25.62 / 25.69 | 23.95 / 24.02 | 1.07 / 1.07 | loss | 1.07 / 1.07 | loss | 3 / 2 |
| emit short lines | vela | blood std | 20.20 / 19.80 | 18.77 / 18.64 | 1.08 / 1.06 | loss | 1.08 / 1.06 | undecided | 2 / 3 |
| map page 16 MiB | vela sparse | rust memmap2 | 5.83 / 5.81 | 5.46 / 5.45 | 1.07 / 1.07 | loss | 1.09 / 1.08 | loss | 2 / 2 |
| map line 256 MiB | vela sparse | blood mmap_ro | 17.55 / 17.64 | 16.51 / 16.60 | 1.06 / 1.06 | loss | 1.12 / 1.12 | loss | 3 / 2 |
| inflate-9-mixed | vela | blood | 31.84 / 31.82 | 30.02 / 30.02 | 1.06 / 1.06 | loss | 1.07 / 1.07 | loss | 2 / 6 |
| copy tiny | vela | rust windows | 2229.6 / 2226.7 | 2097.0 / 2109.6 | 1.06 / 1.06 | loss | 1.01 / 1.00 | tie | 7 / 7 |
| search: newlines | vela | blood | 10.02 / 10.02 | 9.47 / 9.46 | 1.06 / 1.06 | loss | 1.03 / 1.03 | undecided | 2 / 2 |
| compress-1-log-4m | vela | libdeflate | 8.72 / 8.73 | 8.24 / 8.24 | 1.06 / 1.06 | loss | 1.06 / 1.06 | loss | 2 / 3 |
| map page 1 MiB | vela map | rust 1 MiB stream | 4.42 / 4.46 | 4.19 / 4.22 | 1.06 / 1.06 | loss | 1.24 / 1.24 | loss | 2 / 2 |
| compress-short-1-200 | vela | apple-zlib | 60.80 / 60.64 | 57.46 / 57.48 | 1.06 / 1.06 | loss | 1.06 / 1.06 | loss | 3 / 2 |
| gunzip source | vela | gzip | 7.17 / 7.07 | 6.77 / 6.74 | 1.06 / 1.05 | loss | 1.15 / 1.13 | loss | 3 / 3 |
| size small | vela | rust std | 159.4 / 160.8 | 151.4 / 152.6 | 1.05 / 1.05 | loss | 1.05 / 1.05 | loss | 2 / 2 |
| map line 16 MiB | vela sparse | rust fs::read | 9.12 / 9.21 | 8.70 / 8.72 | 1.05 / 1.06 | loss | 1.03 / 1.05 | undecided | 3 / 2 |
| inflate-1-source | vela | blood | 28.83 / 28.89 | 27.43 / 27.43 | 1.05 / 1.05 | loss | 1.05 / 1.05 | loss | 3 / 2 |
| sum column | vela blocks | rust tuned | 48.46 / 48.42 | 46.07 / 46.00 | 1.05 / 1.05 | loss | 1.05 / 1.05 | loss | 3 / 2 |
| compress-9-events-4m | vela | rust-miniz | 64.50 / 64.46 | 61.35 / 61.37 | 1.05 / 1.05 | loss | 1.05 / 1.05 | loss | 3 / 2 |
| map page 16 MiB | vela sparse | rust 1 MiB stream | 5.83 / 5.81 | 5.51 / 5.57 | 1.06 / 1.04 | undecided | 1.07 / 1.05 | loss | 2 / 2 |
| map one 1 MiB | vela map | blood Fs.read | 4.44 / 4.49 | 4.23 / 4.28 | 1.05 / 1.05 | loss | 1.23 / 1.23 | loss | 2 / 2 |
| scale tiny 1 | vela | rust rayon | 166.2 / 167.0 | 158.7 / 159.1 | 1.05 / 1.05 | loss | 1.05 / 1.05 | loss | 7 / 6 |
| map line 16 MiB | vela sparse | blood Fs.read | 9.12 / 9.21 | 8.71 / 8.78 | 1.05 / 1.05 | loss | 1.04 / 1.04 | inconclusive | 3 / 2 |
| scale tiny 1 | vela | blood pool | 166.2 / 167.0 | 159.0 / 159.0 | 1.05 / 1.05 | loss | 1.05 / 1.05 | loss | 7 / 6 |
| size small | vela | blood std | 159.4 / 160.8 | 151.8 / 153.8 | 1.05 / 1.05 | loss | 1.05 / 1.05 | loss | 2 / 2 |
| map page 1 MiB | vela map | blood Fs.read | 4.42 / 4.46 | 4.23 / 4.25 | 1.05 / 1.05 | loss | 1.23 / 1.23 | loss | 2 / 2 |
| map one 1 MiB | vela map | rust fs::read | 4.44 / 4.49 | 4.24 / 4.29 | 1.05 / 1.05 | loss | 1.23 / 1.23 | loss | 2 / 2 |
| read small | vela held | rust reused | 383.5 / 402.9 | 373.0 / 378.6 | 1.03 / 1.06 | undecided | 1.03 / 1.06 | undecided | 2 / 5 |
| inflate-6-message16k | vela | apple-zlib | 10.49 / 10.49 | 10.03 / 10.04 | 1.05 / 1.05 | loss | 1.05 / 1.04 | loss | 2 / 6 |
| map page 16 MiB | vela sparse | blood mmap_ro | 5.83 / 5.81 | 5.57 / 5.57 | 1.05 / 1.04 | loss | 1.07 / 1.06 | loss | 2 / 2 |
| read small | vela | rust reused | 384.7 / 400.5 | 373.0 / 378.6 | 1.03 / 1.06 | undecided | 1.03 / 1.06 | undecided | 2 / 5 |
| gunzip-6-mixed | vela | blood | 33.69 / 33.62 | 33.09 / 31.41 | 1.02 / 1.07 | undecided | 1.02 / 1.07 | undecided | 2 / 4 |
| map page 1 MiB | vela map | rust fs::read | 4.42 / 4.46 | 4.24 / 4.27 | 1.04 / 1.04 | loss | 1.23 / 1.22 | loss | 2 / 2 |
| copy tiny | vela 6 workers | rust 6 workers | 735.6 / 736.6 | 705.6 / 707.5 | 1.04 / 1.04 | loss | 1.02 / 1.02 | tie | 7 / 7 |
| search: newlines | vela | C libc | 10.02 / 10.02 | 9.64 / 9.60 | 1.04 / 1.04 | undecided | 1.01 / 1.02 | tie | 2 / 2 |
| read small | vela held | rust pread | 383.5 / 402.9 | 374.7 / 380.7 | 1.02 / 1.06 | undecided | 1.02 / 1.06 | undecided | 2 / 5 |
| read small | vela | rust pread | 384.7 / 400.5 | 374.7 / 380.7 | 1.03 / 1.05 | undecided | 1.03 / 1.05 | undecided | 2 / 5 |
| inflate-6-message1k | vela | libdeflate | 25.80 / 25.78 | 24.83 / 24.80 | 1.04 / 1.04 | loss | 1.04 / 1.04 | loss | 2 / 6 |
| scale tiny 6 | vela | rust rayon | 722.7 / 720.5 | 694.2 / 696.4 | 1.04 / 1.03 | loss | 1.04 / 1.03 | undecided | 6 / 5 |
| hash tiny | vela 6 workers | rust 6 workers | 718.9 / 716.9 | 692.9 / 692.1 | 1.04 / 1.04 | undecided | 1.03 / 1.03 | tie | 7 / 7 |
| copy tiny | vela 6 workers | blood 6 workers | 735.6 / 736.6 | 709.7 / 712.6 | 1.04 / 1.03 | undecided | 1.01 / 1.01 | tie | 7 / 7 |
| compress-short-6-1000 | vela | apple-zlib | 31.05 / 31.02 | 30.02 / 30.02 | 1.03 / 1.03 | loss | 1.04 / 1.04 | loss | 3 / 2 |
| count folder | vela | blood | 138.2 / 137.0 | 134.9 / 131.5 | 1.02 / 1.04 | undecided | 1.02 / 1.04 | undecided | 5 / 3 |
| at 4KB | vela | rust std | 77.04 / 77.24 | 74.55 / 75.16 | 1.03 / 1.03 | undecided | 1.03 / 1.03 | undecided | 2 / 2 |
| read 1MB | vela held | rust reused | 33.83 / 33.94 | 32.92 / 32.92 | 1.03 / 1.03 | undecided (noisy) | 1.03 / 1.03 | undecided | 2 / 3 |
| copy to stdout | vela | cat | 10.08 / 10.22 | 9.89 / 9.85 | 1.02 / 1.04 | undecided | 1.06 / 1.07 | undecided | 2 / 3 |
| scale tiny 6 | vela | blood pool | 722.7 / 720.5 | 701.2 / 703.3 | 1.03 / 1.02 | undecided | 1.02 / 1.02 | tie | 6 / 5 |
| regex matches common alternation | vela | rust | 9.85 / 10.02 | 9.66 / 9.68 | 1.02 / 1.03 | undecided | 1.01 / 1.01 | tie | 2 / 3 |
| map page 1 GiB | vela sparse | rust memmap2 | 36.24 / 34.87 | 36.46 / 36.18 | 0.99 / 0.96 | undecided (noisy) | 1.06 / 1.02 | undecided | 2 / 2 |
| map one 1 MiB | vela sparse | blood mmap_ro | 2.18 / 2.20 | 2.19 / 2.30 | 1.00 / 0.95 | undecided | 1.08 / 1.05 | loss | 2 / 2 |
| gunzip-6-log | vela | blood | 18.91 / 18.90 | 20.02 / 18.77 | 0.94 / 1.01 | undecided | 0.96 / 1.01 | undecided | 3 / 3 |
| text 256MB | vela | blood std | 95.73 / 96.86 | 97.47 / 100.03 | 0.98 / 0.97 | undecided | 0.98 / 0.98 | tie | 2 / 3 |
| map one 1 GiB | vela map | rust memmap2 willneed | 22.89 / 22.69 | 23.74 / 23.12 | 0.96 / 0.98 | undecided (noisy) | 1.06 / 1.07 | inconclusive | 2 / 2 |
| hash mixed | vela | blood pool | 432.8 / 440.6 | 466.3 / 467.5 | 0.93 / 0.94 | undecided | 0.98 / 1.00 | tie | 7 / 8 |
| hash mixed | vela | rust rayon | 432.8 / 440.6 | 474.8 / 475.7 | 0.91 / 0.93 | undecided | 0.81 / 0.82 | win | 7 / 8 |

## What is missing

- **GNU grep** is not on this Mac. The rows named BSD grep are Apple's grep. Nothing here compares Vela with GNU grep.
- **The Silesia corpus** is not on this Mac. Compression ran on this repository's own corpus. Ratios and speeds cannot be set beside published Silesia results.
- Every input had been read before the clocks started, so files came from the page cache. Nothing here describes a cold disk.
- Blood's rows for regular expressions, source search and the homepage tasks run its own command-line tools, such as bgrep, and not programs written for the task.
- These results say nothing about Linux or other processors.

## Machine and versions

- vela 0.9.0-dev (arm64 macOS), commit 68146d50d58fcb83323042987ef23cc038a05d89
- Compiler driver: default, which is the standalone compiler, written in Vela. The raw files have the hashes of its programs.
- Apple M4 Pro, 14 cores of which 10 are performance cores, macOS 27.2.1, on AC Power
- Priority of the harness and every program: nice 0, background no, qos user interactive, disk default
- rustc: rustc 1.98.1 (48a229cea 2026-09-01)
- cargo: cargo 1.98.1 (797e8a9bc 2026-08-05)
- blood: blood 0.0.24 (store vintage #e480e909)
- clang: Apple clang version 21.0.0 (clang-2100.5.3.3)
- ripgrep: ripgrep 16.0.0
- bsd grep: grep (BSD grep, GNU compatible) 2.6.0-FreeBSD
- libdeflate-gzip: gzip compression program v1.27
- python: 3.12.16
- Load average in 9,700 rounds: median 2.5, highest 8.3. The raw files have it for each round.
- The timing lock was held 781 times, for at most 8.3 s. Holds over the agreed 8 s: 1.
- 28 of 382 rows were noisy: samples that spread widely, time on efficiency cores or a load above the number of cores. The mark never changes a verdict.

## Conditions during the run

Noted by hand.

- The macOS service `fseventsd` kept one of the 14 cores busy during every round, for every program alike. It had used 1640 minutes and 40 seconds of processor time at 02:52:03, before the first build. Until 04:08:00, just after the last timing, it used another 77 minutes and 26 seconds. That time is not part of any number here. Nobody else was running heavy jobs.
- We have no run without this service, so we cannot tell how much it slowed the rows with 10 workers, which would use all 10 performance cores. Their samples spread more than those with one worker: 3.0% against 1.6% between the quartiles of the CPU time, in the median over Vela, Rust and Blood. The two passes differ by a median of 0.6% there, and of 0.2% with one worker.

## Whole files and reads at a position

### Native programs, file

| Case | Vela | Rival | Vela CPU ms | Rival CPU ms | CPU ratio | CPU verdict | Wall ratio | Wall verdict | Load |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | --- | ---: |
| read small | vela | rust std | 384.7 / 400.5 | 387.2 / 405.0 | 0.99 / 0.99 | tie | 0.99 / 0.99 | tie | 2 / 5 |
| read small | vela | rust pread | 384.7 / 400.5 | 374.7 / 380.7 | 1.03 / 1.05 | undecided | 1.03 / 1.05 | undecided | 2 / 5 |
| read small | vela | blood std | 384.7 / 400.5 | 389.2 / 395.3 | 0.99 / 1.01 | tie | 0.99 / 1.02 | tie | 2 / 5 |
| read small | vela | rust reused | 384.7 / 400.5 | 373.0 / 378.6 | 1.03 / 1.06 | undecided | 1.03 / 1.06 | undecided | 2 / 5 |
| read small | vela | blood reused | 384.7 / 400.5 | 383.9 / 399.2 | 1.00 / 1.00 | tie | 1.00 / 1.01 | tie | 2 / 5 |
| read small | vela held | rust std | 383.5 / 402.9 | 387.2 / 405.0 | 0.99 / 0.99 | tie | 0.99 / 1.00 | tie | 2 / 5 |
| read small | vela held | rust pread | 383.5 / 402.9 | 374.7 / 380.7 | 1.02 / 1.06 | undecided | 1.02 / 1.06 | undecided | 2 / 5 |
| read small | vela held | blood std | 383.5 / 402.9 | 389.2 / 395.3 | 0.99 / 1.02 | tie | 0.99 / 1.02 | tie | 2 / 5 |
| read small | vela held | rust reused | 383.5 / 402.9 | 373.0 / 378.6 | 1.03 / 1.06 | undecided | 1.03 / 1.06 | undecided | 2 / 5 |
| read small | vela held | blood reused | 383.5 / 402.9 | 383.9 / 399.2 | 1.00 / 1.01 | tie | 1.00 / 1.01 | tie | 2 / 5 |
| text small | vela | rust std | 397.2 / 397.3 | 431.8 / 430.1 | 0.92 / 0.92 | win | 0.92 / 0.92 | win | 2 / 2 |
| text small | vela | rust pread | 397.2 / 397.3 | 420.5 / 420.3 | 0.94 / 0.95 | win | 0.95 / 0.95 | win | 2 / 2 |
| text small | vela | blood std | 397.2 / 397.3 | 399.7 / 402.0 | 0.99 / 0.99 | tie | 0.99 / 0.99 | tie | 2 / 2 |
| read 64KB | vela | rust std | 46.95 / 46.78 | 48.53 / 48.39 | 0.97 / 0.97 | win | 0.97 / 0.97 | win | 2 / 2 |
| read 64KB | vela | rust pread | 46.95 / 46.78 | 47.18 / 47.05 | 1.00 / 0.99 | tie | 1.00 / 1.00 | tie | 2 / 2 |
| read 64KB | vela | blood std | 46.95 / 46.78 | 48.64 / 48.46 | 0.97 / 0.97 | win | 0.97 / 0.97 | win | 2 / 2 |
| read 64KB | vela | rust reused | 46.95 / 46.78 | 46.34 / 46.30 | 1.01 / 1.01 | tie | 1.01 / 1.01 | tie | 2 / 2 |
| read 64KB | vela | blood reused | 46.95 / 46.78 | 47.60 / 47.58 | 0.99 / 0.98 | tie | 0.99 / 0.98 | tie | 2 / 2 |
| read 64KB | vela held | rust std | 46.95 / 46.78 | 48.53 / 48.39 | 0.97 / 0.97 | win | 0.97 / 0.97 | win | 2 / 2 |
| read 64KB | vela held | rust pread | 46.95 / 46.78 | 47.18 / 47.05 | 1.00 / 0.99 | tie | 1.00 / 0.99 | tie | 2 / 2 |
| read 64KB | vela held | blood std | 46.95 / 46.78 | 48.64 / 48.46 | 0.97 / 0.97 | win | 0.97 / 0.97 | win | 2 / 2 |
| read 64KB | vela held | rust reused | 46.95 / 46.78 | 46.34 / 46.30 | 1.01 / 1.01 | tie | 1.01 / 1.01 | tie | 2 / 2 |
| read 64KB | vela held | blood reused | 46.95 / 46.78 | 47.60 / 47.58 | 0.99 / 0.98 | tie | 0.99 / 0.98 | tie | 2 / 2 |
| text 64KB | vela | rust std | 62.26 / 61.90 | 80.03 / 79.61 | 0.78 / 0.78 | win | 0.78 / 0.78 | win | 2 / 2 |
| text 64KB | vela | rust pread | 62.26 / 61.90 | 78.70 / 78.33 | 0.79 / 0.79 | win | 0.79 / 0.79 | win | 2 / 2 |
| text 64KB | vela | blood std | 62.26 / 61.90 | 63.22 / 62.90 | 0.98 / 0.98 | tie | 0.99 / 0.98 | tie | 2 / 2 |
| write 64KB | vela | rust std | 13.52 / 13.01 | 11.53 / 11.41 | 1.17 / 1.14 | inconclusive (noisy) | 1.13 / 1.20 | inconclusive | 2 / 2 |
| write 64KB | vela | rust pread | 13.52 / 13.01 | 14.57 / 13.95 | 0.93 / 0.93 | inconclusive (noisy) | 0.94 / 0.92 | inconclusive | 2 / 2 |
| write 64KB | vela | blood std | 13.52 / 13.01 | 142.78 / 146.24 | 0.09 / 0.09 | win (noisy) | 0.01 / 0.01 | win | 2 / 2 |
| read 1MB | vela | rust std | 33.88 / 33.89 | 33.43 / 33.42 | 1.01 / 1.01 | tie (noisy) | 1.01 / 1.02 | tie | 2 / 3 |
| read 1MB | vela | rust pread | 33.88 / 33.89 | 33.08 / 33.13 | 1.02 / 1.02 | tie (noisy) | 1.03 / 1.02 | tie | 2 / 3 |
| read 1MB | vela | blood std | 33.88 / 33.89 | 33.48 / 33.50 | 1.01 / 1.01 | tie (noisy) | 1.01 / 1.01 | tie | 2 / 3 |
| read 1MB | vela | rust reused | 33.88 / 33.89 | 32.92 / 32.92 | 1.03 / 1.03 | tie (noisy) | 1.03 / 1.03 | loss | 2 / 3 |
| read 1MB | vela | blood reused | 33.88 / 33.89 | 33.23 / 33.24 | 1.02 / 1.02 | tie (noisy) | 1.02 / 1.02 | tie | 2 / 3 |
| read 1MB | vela held | rust std | 33.83 / 33.94 | 33.43 / 33.42 | 1.01 / 1.02 | tie (noisy) | 1.01 / 1.02 | tie | 2 / 3 |
| read 1MB | vela held | rust pread | 33.83 / 33.94 | 33.08 / 33.13 | 1.02 / 1.02 | tie (noisy) | 1.02 / 1.03 | tie | 2 / 3 |
| read 1MB | vela held | blood std | 33.83 / 33.94 | 33.48 / 33.50 | 1.01 / 1.01 | tie (noisy) | 1.01 / 1.01 | tie | 2 / 3 |
| read 1MB | vela held | rust reused | 33.83 / 33.94 | 32.92 / 32.92 | 1.03 / 1.03 | undecided (noisy) | 1.03 / 1.03 | undecided | 2 / 3 |
| read 1MB | vela held | blood reused | 33.83 / 33.94 | 33.23 / 33.24 | 1.02 / 1.02 | tie (noisy) | 1.02 / 1.02 | tie | 2 / 3 |
| text 1MB | vela | rust std | 87.24 / 87.37 | 157.90 / 157.23 | 0.55 / 0.56 | win | 0.55 / 0.56 | win | 2 / 3 |
| text 1MB | vela | rust pread | 87.24 / 87.37 | 157.35 / 157.18 | 0.55 / 0.56 | win | 0.56 / 0.56 | win | 2 / 3 |
| text 1MB | vela | blood std | 87.24 / 87.37 | 90.59 / 90.55 | 0.96 / 0.96 | inconclusive | 0.96 / 0.97 | inconclusive | 2 / 3 |
| read 16MB | vela | rust std | 27.10 / 26.86 | 26.73 / 26.50 | 1.01 / 1.01 | tie | 1.01 / 1.01 | tie | 2 / 3 |
| read 16MB | vela | rust pread | 27.10 / 26.86 | 26.53 / 26.65 | 1.02 / 1.01 | tie | 1.02 / 1.01 | tie | 2 / 3 |
| read 16MB | vela | blood std | 27.10 / 26.86 | 26.87 / 26.73 | 1.01 / 1.00 | tie | 1.01 / 1.01 | tie | 2 / 3 |
| read 16MB | vela | rust reused | 27.10 / 26.86 | 26.60 / 26.51 | 1.02 / 1.01 | tie | 1.02 / 1.01 | tie | 2 / 3 |
| read 16MB | vela | blood reused | 27.10 / 26.86 | 26.70 / 26.66 | 1.02 / 1.01 | tie | 1.02 / 1.01 | tie | 2 / 3 |
| read 16MB | vela held | rust std | 26.87 / 26.59 | 26.73 / 26.50 | 1.01 / 1.00 | tie | 1.01 / 1.01 | tie | 2 / 3 |
| read 16MB | vela held | rust pread | 26.87 / 26.59 | 26.53 / 26.65 | 1.01 / 1.00 | tie | 1.01 / 1.00 | tie | 2 / 3 |
| read 16MB | vela held | blood std | 26.87 / 26.59 | 26.87 / 26.73 | 1.00 / 0.99 | tie | 1.00 / 1.00 | tie | 2 / 3 |
| read 16MB | vela held | rust reused | 26.87 / 26.59 | 26.60 / 26.51 | 1.01 / 1.00 | tie | 1.01 / 1.00 | tie | 2 / 3 |
| read 16MB | vela held | blood reused | 26.87 / 26.59 | 26.70 / 26.66 | 1.01 / 1.00 | tie | 1.01 / 1.00 | tie | 2 / 3 |
| text 16MB | vela | rust std | 72.77 / 72.68 | 133.25 / 132.83 | 0.55 / 0.55 | win | 0.55 / 0.55 | win | 2 / 3 |
| text 16MB | vela | rust pread | 72.77 / 72.68 | 132.85 / 133.05 | 0.55 / 0.55 | win | 0.55 / 0.55 | win | 2 / 3 |
| text 16MB | vela | blood std | 72.77 / 72.68 | 76.80 / 76.70 | 0.95 / 0.95 | win | 0.95 / 0.95 | win | 2 / 3 |
| write 16MB | vela | rust std | 16.81 / 17.11 | 17.09 / 16.78 | 0.98 / 1.02 | tie (noisy) | 0.99 / 0.98 | tie | 2 / 3 |
| write 16MB | vela | rust pread | 16.81 / 17.11 | 20.07 / 19.08 | 0.84 / 0.90 | inconclusive (noisy) | 0.83 / 0.93 | inconclusive | 2 / 3 |
| write 16MB | vela | blood std | 16.81 / 17.11 | 26.23 / 27.52 | 0.64 / 0.62 | win (noisy) | 0.12 / 0.11 | win | 2 / 3 |
| read 119MB | vela | rust std | 45.02 / 45.53 | 44.56 / 45.13 | 1.01 / 1.01 | tie | 1.01 / 1.01 | tie | 2 / 3 |
| read 119MB | vela | rust pread | 45.02 / 45.53 | 44.57 / 45.07 | 1.01 / 1.01 | tie | 1.01 / 1.01 | tie | 2 / 3 |
| read 119MB | vela | blood std | 45.02 / 45.53 | 44.66 / 45.06 | 1.01 / 1.01 | tie | 1.01 / 1.01 | tie | 2 / 3 |
| read 119MB | vela | rust reused | 45.02 / 45.53 | 44.59 / 45.13 | 1.01 / 1.01 | tie | 1.01 / 1.01 | tie | 2 / 3 |
| read 119MB | vela | blood reused | 45.02 / 45.53 | 44.80 / 45.08 | 1.00 / 1.01 | tie | 1.01 / 1.01 | tie | 2 / 3 |
| read 119MB | vela held | rust std | 44.95 / 45.46 | 44.56 / 45.13 | 1.01 / 1.01 | tie | 1.01 / 1.01 | tie | 2 / 3 |
| read 119MB | vela held | rust pread | 44.95 / 45.46 | 44.57 / 45.07 | 1.01 / 1.01 | tie | 1.01 / 1.01 | tie | 2 / 3 |
| read 119MB | vela held | blood std | 44.95 / 45.46 | 44.66 / 45.06 | 1.01 / 1.01 | tie | 1.01 / 1.01 | tie | 2 / 3 |
| read 119MB | vela held | rust reused | 44.95 / 45.46 | 44.59 / 45.13 | 1.01 / 1.01 | tie | 1.01 / 1.01 | tie | 2 / 3 |
| read 119MB | vela held | blood reused | 44.95 / 45.46 | 44.80 / 45.08 | 1.00 / 1.01 | tie | 1.00 / 1.01 | tie | 2 / 3 |
| text 119MB | vela | rust std | 81.39 / 82.00 | 131.55 / 132.11 | 0.62 / 0.62 | win | 0.62 / 0.63 | win | 2 / 2 |
| text 119MB | vela | rust pread | 81.39 / 82.00 | 131.21 / 132.03 | 0.62 / 0.62 | win | 0.62 / 0.63 | win | 2 / 2 |
| text 119MB | vela | blood std | 81.39 / 82.00 | 80.95 / 81.37 | 1.01 / 1.01 | tie | 1.01 / 1.01 | tie | 2 / 2 |
| read 256MB | vela | rust std | 54.80 / 55.45 | 54.17 / 54.82 | 1.01 / 1.01 | tie | 1.01 / 1.01 | tie | 2 / 3 |
| read 256MB | vela | rust pread | 54.80 / 55.45 | 54.39 / 54.86 | 1.01 / 1.01 | tie | 1.01 / 1.01 | tie | 2 / 3 |
| read 256MB | vela | blood std | 54.80 / 55.45 | 54.27 / 55.03 | 1.01 / 1.01 | tie | 1.01 / 1.01 | tie | 2 / 3 |
| read 256MB | vela | rust reused | 54.80 / 55.45 | 54.43 / 54.85 | 1.01 / 1.01 | tie | 1.01 / 1.01 | tie | 2 / 3 |
| read 256MB | vela | blood reused | 54.80 / 55.45 | 54.35 / 55.00 | 1.01 / 1.01 | tie | 1.01 / 1.01 | tie | 2 / 3 |
| read 256MB | vela held | rust std | 54.97 / 55.52 | 54.17 / 54.82 | 1.01 / 1.01 | tie | 1.02 / 1.01 | tie | 2 / 3 |
| read 256MB | vela held | rust pread | 54.97 / 55.52 | 54.39 / 54.86 | 1.01 / 1.01 | tie | 1.01 / 1.01 | tie | 2 / 3 |
| read 256MB | vela held | blood std | 54.97 / 55.52 | 54.27 / 55.03 | 1.01 / 1.01 | tie | 1.01 / 1.01 | tie | 2 / 3 |
| read 256MB | vela held | rust reused | 54.97 / 55.52 | 54.43 / 54.85 | 1.01 / 1.01 | tie | 1.01 / 1.01 | tie | 2 / 3 |
| read 256MB | vela held | blood reused | 54.97 / 55.52 | 54.35 / 55.00 | 1.01 / 1.01 | tie | 1.01 / 1.01 | tie | 2 / 3 |
| text 256MB | vela | rust std | 95.73 / 96.86 | 150.03 / 150.37 | 0.64 / 0.64 | win | 0.65 / 0.65 | win | 2 / 3 |
| text 256MB | vela | rust pread | 95.73 / 96.86 | 150.03 / 150.20 | 0.64 / 0.64 | win | 0.65 / 0.65 | win | 2 / 3 |
| text 256MB | vela | blood std | 95.73 / 96.86 | 97.47 / 100.03 | 0.98 / 0.97 | undecided | 0.98 / 0.98 | tie | 2 / 3 |
| write 256MB | vela | rust std | 73.63 / 74.62 | 73.77 / 76.26 | 1.00 / 0.98 | tie | 1.00 / 0.98 | tie | 2 / 2 |
| write 256MB | vela | rust pread | 73.63 / 74.62 | 74.80 / 74.84 | 0.98 / 1.00 | tie | 0.99 / 1.01 | tie | 2 / 2 |
| write 256MB | vela | blood std | 73.63 / 74.62 | 72.62 / 73.56 | 1.01 / 1.01 | tie (noisy) | 0.45 / 0.44 | win | 2 / 2 |
| read 1GB | vela | rust std | 100.0 / 100.0 | 100.0 / 100.0 | 1.00 / 1.00 | tie | 1.01 / 1.01 | tie | 2 / 3 |
| read 1GB | vela | rust pread | 100.0 / 100.0 | 100.0 / 100.0 | 1.00 / 1.00 | tie | 1.01 / 1.01 | tie | 2 / 3 |
| read 1GB | vela | blood std | 100.0 / 100.0 | 150.0 / 150.0 | 0.67 / 0.67 | win | 0.67 / 0.68 | win | 2 / 3 |
| read 1GB | vela | rust reused | 100.0 / 100.0 | 100.0 / 100.0 | 1.00 / 1.00 | tie | 1.01 / 1.01 | tie | 2 / 3 |
| read 1GB | vela | blood reused | 100.0 / 100.0 | 150.0 / 150.0 | 0.67 / 0.67 | win | 0.67 / 0.67 | win | 2 / 3 |
| read 1GB | vela held | rust std | 100.0 / 100.0 | 100.0 / 100.0 | 1.00 / 1.00 | tie | 1.01 / 1.01 | tie | 2 / 3 |
| read 1GB | vela held | rust pread | 100.0 / 100.0 | 100.0 / 100.0 | 1.00 / 1.00 | tie | 1.01 / 1.01 | tie | 2 / 3 |
| read 1GB | vela held | blood std | 100.0 / 100.0 | 150.0 / 150.0 | 0.67 / 0.67 | win | 0.67 / 0.67 | win | 2 / 3 |
| read 1GB | vela held | rust reused | 100.0 / 100.0 | 100.0 / 100.0 | 1.00 / 1.00 | tie | 1.01 / 1.01 | tie | 2 / 3 |
| read 1GB | vela held | blood reused | 100.0 / 100.0 | 150.0 / 150.0 | 0.67 / 0.67 | win | 0.67 / 0.67 | win | 2 / 3 |
| text 1GB | vela | rust std | 150.0 / 150.0 | 220.0 / 218.8 | 0.68 / 0.69 | win | 0.71 / 0.71 | win | 2 / 3 |
| text 1GB | vela | rust pread | 150.0 / 150.0 | 220.0 / 220.0 | 0.68 / 0.68 | win | 0.71 / 0.71 | win | 2 / 3 |
| text 1GB | vela | blood std | 150.0 / 150.0 | 209.8 / 208.8 | 0.72 / 0.72 | win | 0.75 / 0.75 | win | 2 / 3 |
| size small | vela | rust std | 159.4 / 160.8 | 151.4 / 152.6 | 1.05 / 1.05 | loss | 1.05 / 1.05 | loss | 2 / 2 |
| size small | vela | blood std | 159.4 / 160.8 | 151.8 / 153.8 | 1.05 / 1.05 | loss | 1.05 / 1.05 | loss | 2 / 2 |
| at 4KB | vela | rust std | 77.04 / 77.24 | 74.55 / 75.16 | 1.03 / 1.03 | undecided | 1.03 / 1.03 | undecided | 2 / 2 |
| at 4KB | vela | blood std | 77.04 / 77.24 | 75.63 / 75.92 | 1.02 / 1.02 | tie | 1.02 / 1.02 | tie | 2 / 2 |
| at 64KB | vela | rust std | 38.77 / 38.82 | 38.07 / 38.15 | 1.02 / 1.02 | tie | 1.02 / 1.02 | tie | 2 / 2 |
| at 64KB | vela | blood std | 38.77 / 38.82 | 38.49 / 38.57 | 1.01 / 1.01 | tie | 1.01 / 1.01 | tie | 2 / 2 |
| at 1024KB | vela | rust std | 27.28 / 27.41 | 27.34 / 27.53 | 1.00 / 1.00 | tie | 1.00 / 1.00 | tie | 2 / 2 |
| at 1024KB | vela | blood std | 27.28 / 27.41 | 27.46 / 27.57 | 0.99 / 0.99 | tie | 0.99 / 1.00 | tie | 2 / 2 |

## Mapped files

### Native programs, map

| Case | Vela | Rival | Vela CPU ms | Rival CPU ms | CPU ratio | CPU verdict | Wall ratio | Wall verdict | Load |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | --- | ---: |
| map page 1 MiB | vela map | rust memmap2 | 4.42 / 4.46 | 4.42 / 4.44 | 1.00 / 1.00 | tie | 1.18 / 1.18 | loss | 2 / 2 |
| map page 1 MiB | vela map | rust memmap2 willneed | 4.42 / 4.46 | 3.95 / 3.97 | 1.12 / 1.12 | loss | 1.31 / 1.31 | loss | 2 / 2 |
| map page 1 MiB | vela map | rust fs::read | 4.42 / 4.46 | 4.24 / 4.27 | 1.04 / 1.04 | loss | 1.23 / 1.22 | loss | 2 / 2 |
| map page 1 MiB | vela map | blood mmap_ro | 4.42 / 4.46 | 4.47 / 4.52 | 0.99 / 0.99 | tie | 1.17 / 1.17 | loss | 2 / 2 |
| map page 1 MiB | vela map | blood Fs.read | 4.42 / 4.46 | 4.23 / 4.25 | 1.05 / 1.05 | loss | 1.23 / 1.23 | loss | 2 / 2 |
| map page 1 MiB | vela map | rust 1 MiB stream | 4.42 / 4.46 | 4.19 / 4.22 | 1.06 / 1.06 | loss | 1.24 / 1.24 | loss | 2 / 2 |
| map page 1 MiB | vela sparse | rust memmap2 | 4.86 / 4.89 | 4.42 / 4.44 | 1.10 / 1.10 | loss | 1.27 / 1.27 | loss | 2 / 2 |
| map page 1 MiB | vela sparse | rust memmap2 willneed | 4.86 / 4.89 | 3.95 / 3.97 | 1.23 / 1.23 | loss | 1.41 / 1.41 | loss | 2 / 2 |
| map page 1 MiB | vela sparse | rust fs::read | 4.86 / 4.89 | 4.24 / 4.27 | 1.15 / 1.15 | loss | 1.32 / 1.32 | loss | 2 / 2 |
| map page 1 MiB | vela sparse | blood mmap_ro | 4.86 / 4.89 | 4.47 / 4.52 | 1.09 / 1.08 | loss | 1.26 / 1.25 | loss | 2 / 2 |
| map page 1 MiB | vela sparse | blood Fs.read | 4.86 / 4.89 | 4.23 / 4.25 | 1.15 / 1.15 | loss | 1.32 / 1.32 | loss | 2 / 2 |
| map page 1 MiB | vela sparse | rust 1 MiB stream | 4.86 / 4.89 | 4.19 / 4.22 | 1.16 / 1.16 | loss | 1.34 / 1.33 | loss | 2 / 2 |
| map page 16 MiB | vela map | rust memmap2 | 5.01 / 5.10 | 5.46 / 5.45 | 0.92 / 0.94 | win | 0.94 / 0.96 | win | 2 / 2 |
| map page 16 MiB | vela map | rust memmap2 willneed | 5.01 / 5.10 | 4.29 / 4.24 | 1.17 / 1.20 | loss | 1.17 / 1.20 | loss | 2 / 2 |
| map page 16 MiB | vela map | rust fs::read | 5.01 / 5.10 | 7.19 / 7.29 | 0.70 / 0.70 | win | 0.71 / 0.70 | win | 2 / 2 |
| map page 16 MiB | vela map | blood mmap_ro | 5.01 / 5.10 | 5.57 / 5.57 | 0.90 / 0.92 | win | 0.93 / 0.94 | win | 2 / 2 |
| map page 16 MiB | vela map | blood Fs.read | 5.01 / 5.10 | 7.20 / 7.33 | 0.70 / 0.70 | win | 0.71 / 0.70 | win | 2 / 2 |
| map page 16 MiB | vela map | rust 1 MiB stream | 5.01 / 5.10 | 5.51 / 5.57 | 0.91 / 0.92 | win | 0.93 / 0.93 | win | 2 / 2 |
| map page 16 MiB | vela sparse | rust memmap2 | 5.83 / 5.81 | 5.46 / 5.45 | 1.07 / 1.07 | loss | 1.09 / 1.08 | loss | 2 / 2 |
| map page 16 MiB | vela sparse | rust memmap2 willneed | 5.83 / 5.81 | 4.29 / 4.24 | 1.36 / 1.37 | loss | 1.35 / 1.36 | loss | 2 / 2 |
| map page 16 MiB | vela sparse | rust fs::read | 5.83 / 5.81 | 7.19 / 7.29 | 0.81 / 0.80 | win | 0.82 / 0.80 | win | 2 / 2 |
| map page 16 MiB | vela sparse | blood mmap_ro | 5.83 / 5.81 | 5.57 / 5.57 | 1.05 / 1.04 | loss | 1.07 / 1.06 | loss | 2 / 2 |
| map page 16 MiB | vela sparse | blood Fs.read | 5.83 / 5.81 | 7.20 / 7.33 | 0.81 / 0.79 | win | 0.82 / 0.79 | win | 2 / 2 |
| map page 16 MiB | vela sparse | rust 1 MiB stream | 5.83 / 5.81 | 5.51 / 5.57 | 1.06 / 1.04 | undecided | 1.07 / 1.05 | loss | 2 / 2 |
| map page 256 MiB | vela map | rust memmap2 | 6.21 / 6.83 | 8.92 / 9.12 | 0.70 / 0.75 | win (noisy) | 0.76 / 0.82 | win | 2 / 2 |
| map page 256 MiB | vela map | rust memmap2 willneed | 6.21 / 6.83 | 6.61 / 7.11 | 0.94 / 0.96 | inconclusive (noisy) | 1.01 / 1.04 | undecided | 2 / 2 |
| map page 256 MiB | vela map | rust fs::read | 6.21 / 6.83 | 24.57 / 24.73 | 0.25 / 0.28 | win (noisy) | 0.27 / 0.29 | win | 2 / 2 |
| map page 256 MiB | vela map | blood mmap_ro | 6.21 / 6.83 | 9.17 / 9.41 | 0.68 / 0.73 | win (noisy) | 0.74 / 0.80 | win | 2 / 2 |
| map page 256 MiB | vela map | blood Fs.read | 6.21 / 6.83 | 40.02 / 40.02 | 0.16 / 0.17 | win (noisy) | 0.17 / 0.18 | win | 2 / 2 |
| map page 256 MiB | vela map | rust 1 MiB stream | 6.21 / 6.83 | 13.60 / 13.85 | 0.46 / 0.49 | win (noisy) | 0.51 / 0.55 | win | 2 / 2 |
| map page 256 MiB | vela sparse | rust memmap2 | 9.12 / 9.24 | 8.92 / 9.12 | 1.02 / 1.01 | tie (noisy) | 1.05 / 1.04 | inconclusive | 2 / 2 |
| map page 256 MiB | vela sparse | rust memmap2 willneed | 9.12 / 9.24 | 6.61 / 7.11 | 1.38 / 1.30 | loss (noisy) | 1.38 / 1.31 | loss | 2 / 2 |
| map page 256 MiB | vela sparse | rust fs::read | 9.12 / 9.24 | 24.57 / 24.73 | 0.37 / 0.37 | win (noisy) | 0.37 / 0.37 | win | 2 / 2 |
| map page 256 MiB | vela sparse | blood mmap_ro | 9.12 / 9.24 | 9.17 / 9.41 | 0.99 / 0.98 | tie (noisy) | 1.02 / 1.01 | tie | 2 / 2 |
| map page 256 MiB | vela sparse | blood Fs.read | 9.12 / 9.24 | 40.02 / 40.02 | 0.23 / 0.23 | win (noisy) | 0.23 / 0.23 | win | 2 / 2 |
| map page 256 MiB | vela sparse | rust 1 MiB stream | 9.12 / 9.24 | 13.60 / 13.85 | 0.67 / 0.67 | win (noisy) | 0.70 / 0.69 | win | 2 / 2 |
| map page 1 GiB | vela map | rust memmap2 | 24.07 / 23.50 | 36.46 / 36.18 | 0.66 / 0.65 | win (noisy) | 0.74 / 0.73 | win | 2 / 2 |
| map page 1 GiB | vela map | rust memmap2 willneed | 24.07 / 23.50 | 26.24 / 25.69 | 0.92 / 0.91 | inconclusive (noisy) | 1.02 / 1.03 | tie | 2 / 2 |
| map page 1 GiB | vela map | rust fs::read | 24.07 / 23.50 | 100.03 / 100.03 | 0.24 / 0.23 | win (noisy) | 0.26 / 0.26 | win | 2 / 2 |
| map page 1 GiB | vela map | blood mmap_ro | 24.07 / 23.50 | 37.52 / 36.95 | 0.64 / 0.64 | win (noisy) | 0.72 / 0.72 | win | 2 / 2 |
| map page 1 GiB | vela map | blood Fs.read | 24.07 / 23.50 | 150.04 / 150.03 | 0.16 / 0.16 | win (noisy) | 0.17 / 0.17 | win | 2 / 2 |
| map page 1 GiB | vela map | rust 1 MiB stream | 24.07 / 23.50 | 52.48 / 52.55 | 0.46 / 0.45 | win (noisy) | 0.52 / 0.51 | win | 2 / 2 |
| map page 1 GiB | vela sparse | rust memmap2 | 36.24 / 34.87 | 36.46 / 36.18 | 0.99 / 0.96 | undecided (noisy) | 1.06 / 1.02 | undecided | 2 / 2 |
| map page 1 GiB | vela sparse | rust memmap2 willneed | 36.24 / 34.87 | 26.24 / 25.69 | 1.38 / 1.36 | loss (noisy) | 1.47 / 1.43 | loss | 2 / 2 |
| map page 1 GiB | vela sparse | rust fs::read | 36.24 / 34.87 | 100.03 / 100.03 | 0.36 / 0.35 | win (noisy) | 0.37 / 0.36 | win | 2 / 2 |
| map page 1 GiB | vela sparse | blood mmap_ro | 36.24 / 34.87 | 37.52 / 36.95 | 0.97 / 0.94 | win (noisy) | 1.03 / 1.00 | undecided | 2 / 2 |
| map page 1 GiB | vela sparse | blood Fs.read | 36.24 / 34.87 | 150.04 / 150.03 | 0.24 / 0.23 | win (noisy) | 0.25 / 0.24 | win | 2 / 2 |
| map page 1 GiB | vela sparse | rust 1 MiB stream | 36.24 / 34.87 | 52.48 / 52.55 | 0.69 / 0.66 | win (noisy) | 0.74 / 0.71 | win | 2 / 2 |
| map line 4 KiB | vela map | rust memmap2 | 4.82 / 4.83 | 5.60 / 5.59 | 0.86 / 0.86 | win | 0.88 / 0.88 | win | 2 / 2 |
| map line 4 KiB | vela map | rust memmap2 willneed | 4.82 / 4.83 | 5.65 / 5.64 | 0.85 / 0.86 | win | 0.87 / 0.87 | win | 2 / 2 |
| map line 4 KiB | vela map | rust fs::read | 4.82 / 4.83 | 4.88 / 4.89 | 0.99 / 0.99 | tie | 1.00 / 1.00 | tie | 2 / 2 |
| map line 4 KiB | vela map | blood mmap_ro | 4.82 / 4.83 | 5.60 / 5.60 | 0.86 / 0.86 | win | 0.88 / 0.88 | win | 2 / 2 |
| map line 4 KiB | vela map | blood Fs.read | 4.82 / 4.83 | 4.86 / 4.88 | 0.99 / 0.99 | tie | 1.00 / 1.00 | tie | 2 / 2 |
| map line 4 KiB | vela map | rust 1 MiB stream | 4.82 / 4.83 | 4.87 / 4.89 | 0.99 / 0.99 | tie | 1.00 / 1.00 | tie | 2 / 2 |
| map line 4 KiB | vela sparse | rust memmap2 | 4.82 / 4.85 | 5.60 / 5.59 | 0.86 / 0.87 | win | 0.88 / 0.88 | win | 2 / 2 |
| map line 4 KiB | vela sparse | rust memmap2 willneed | 4.82 / 4.85 | 5.65 / 5.64 | 0.85 / 0.86 | win | 0.87 / 0.87 | win | 2 / 2 |
| map line 4 KiB | vela sparse | rust fs::read | 4.82 / 4.85 | 4.88 / 4.89 | 0.99 / 0.99 | tie | 1.00 / 1.00 | tie | 2 / 2 |
| map line 4 KiB | vela sparse | blood mmap_ro | 4.82 / 4.85 | 5.60 / 5.60 | 0.86 / 0.87 | win | 0.88 / 0.88 | win | 2 / 2 |
| map line 4 KiB | vela sparse | blood Fs.read | 4.82 / 4.85 | 4.86 / 4.88 | 0.99 / 0.99 | tie | 1.00 / 1.00 | tie | 2 / 2 |
| map line 4 KiB | vela sparse | rust 1 MiB stream | 4.82 / 4.85 | 4.87 / 4.89 | 0.99 / 0.99 | tie | 1.00 / 1.00 | tie | 2 / 2 |
| map line 64 KiB | vela map | rust memmap2 | 6.88 / 6.88 | 9.11 / 9.17 | 0.76 / 0.75 | win | 0.77 / 0.77 | win | 2 / 2 |
| map line 64 KiB | vela map | rust memmap2 willneed | 6.88 / 6.88 | 6.37 / 6.40 | 1.08 / 1.08 | loss | 1.09 / 1.08 | loss | 2 / 2 |
| map line 64 KiB | vela map | rust fs::read | 6.88 / 6.88 | 5.91 / 5.94 | 1.16 / 1.16 | loss | 1.16 / 1.16 | loss | 2 / 2 |
| map line 64 KiB | vela map | blood mmap_ro | 6.88 / 6.88 | 6.39 / 6.37 | 1.08 / 1.08 | loss | 1.08 / 1.09 | loss | 2 / 2 |
| map line 64 KiB | vela map | blood Fs.read | 6.88 / 6.88 | 5.91 / 5.92 | 1.16 / 1.16 | loss | 1.17 / 1.16 | loss | 2 / 2 |
| map line 64 KiB | vela map | rust 1 MiB stream | 6.88 / 6.88 | 5.85 / 5.87 | 1.18 / 1.17 | loss | 1.17 / 1.17 | loss | 2 / 2 |
| map line 64 KiB | vela sparse | rust memmap2 | 6.87 / 6.90 | 9.11 / 9.17 | 0.75 / 0.75 | win | 0.77 / 0.77 | win | 2 / 2 |
| map line 64 KiB | vela sparse | rust memmap2 willneed | 6.87 / 6.90 | 6.37 / 6.40 | 1.08 / 1.08 | loss | 1.09 / 1.09 | loss | 2 / 2 |
| map line 64 KiB | vela sparse | rust fs::read | 6.87 / 6.90 | 5.91 / 5.94 | 1.16 / 1.16 | loss | 1.16 / 1.16 | loss | 2 / 2 |
| map line 64 KiB | vela sparse | blood mmap_ro | 6.87 / 6.90 | 6.39 / 6.37 | 1.07 / 1.08 | loss | 1.08 / 1.09 | loss | 2 / 2 |
| map line 64 KiB | vela sparse | blood Fs.read | 6.87 / 6.90 | 5.91 / 5.92 | 1.16 / 1.17 | loss | 1.17 / 1.17 | loss | 2 / 2 |
| map line 64 KiB | vela sparse | rust 1 MiB stream | 6.87 / 6.90 | 5.85 / 5.87 | 1.17 / 1.17 | loss | 1.18 / 1.18 | loss | 2 / 2 |
| map line 256 KiB | vela map | rust memmap2 | 6.16 / 6.23 | 11.61 / 11.98 | 0.53 / 0.52 | win | 0.55 / 0.54 | win | 2 / 2 |
| map line 256 KiB | vela map | rust memmap2 willneed | 6.16 / 6.23 | 4.73 / 4.78 | 1.30 / 1.30 | loss | 1.29 / 1.29 | loss | 2 / 2 |
| map line 256 KiB | vela map | rust fs::read | 6.16 / 6.23 | 4.63 / 4.66 | 1.33 / 1.34 | loss | 1.31 / 1.32 | loss | 2 / 2 |
| map line 256 KiB | vela map | blood mmap_ro | 6.16 / 6.23 | 4.86 / 4.90 | 1.27 / 1.27 | loss | 1.26 / 1.26 | loss | 2 / 2 |
| map line 256 KiB | vela map | blood Fs.read | 6.16 / 6.23 | 4.57 / 4.61 | 1.35 / 1.35 | loss | 1.33 / 1.33 | loss | 2 / 2 |
| map line 256 KiB | vela map | rust 1 MiB stream | 6.16 / 6.23 | 4.59 / 4.64 | 1.34 / 1.34 | loss | 1.32 / 1.32 | loss | 2 / 2 |
| map line 256 KiB | vela sparse | rust memmap2 | 6.16 / 6.18 | 11.61 / 11.98 | 0.53 / 0.52 | win | 0.55 / 0.53 | win | 2 / 2 |
| map line 256 KiB | vela sparse | rust memmap2 willneed | 6.16 / 6.18 | 4.73 / 4.78 | 1.30 / 1.29 | loss | 1.29 / 1.28 | loss | 2 / 2 |
| map line 256 KiB | vela sparse | rust fs::read | 6.16 / 6.18 | 4.63 / 4.66 | 1.33 / 1.33 | loss | 1.31 / 1.31 | loss | 2 / 2 |
| map line 256 KiB | vela sparse | blood mmap_ro | 6.16 / 6.18 | 4.86 / 4.90 | 1.27 / 1.26 | loss | 1.26 / 1.25 | loss | 2 / 2 |
| map line 256 KiB | vela sparse | blood Fs.read | 6.16 / 6.18 | 4.57 / 4.61 | 1.35 / 1.34 | loss | 1.33 / 1.32 | loss | 2 / 2 |
| map line 256 KiB | vela sparse | rust 1 MiB stream | 6.16 / 6.18 | 4.59 / 4.64 | 1.34 / 1.33 | loss | 1.32 / 1.31 | loss | 2 / 2 |
| map line 1 MiB | vela map | rust memmap2 | 6.53 / 6.53 | 18.97 / 20.49 | 0.34 / 0.32 | win | 0.41 / 0.37 | win | 2 / 2 |
| map line 1 MiB | vela map | rust memmap2 willneed | 6.53 / 6.53 | 4.95 / 4.88 | 1.32 / 1.34 | loss | 1.48 / 1.48 | loss | 2 / 2 |
| map line 1 MiB | vela map | rust fs::read | 6.53 / 6.53 | 5.11 / 5.10 | 1.28 / 1.28 | loss | 1.43 / 1.42 | loss | 2 / 2 |
| map line 1 MiB | vela map | blood mmap_ro | 6.53 / 6.53 | 5.31 / 5.26 | 1.23 / 1.24 | loss | 1.38 / 1.38 | loss | 2 / 2 |
| map line 1 MiB | vela map | blood Fs.read | 6.53 / 6.53 | 5.08 / 5.06 | 1.29 / 1.29 | loss | 1.44 / 1.43 | loss | 2 / 2 |
| map line 1 MiB | vela map | rust 1 MiB stream | 6.53 / 6.53 | 5.06 / 5.07 | 1.29 / 1.29 | loss | 1.44 / 1.43 | loss | 2 / 2 |
| map line 1 MiB | vela sparse | rust memmap2 | 6.99 / 6.96 | 18.97 / 20.49 | 0.37 / 0.34 | win | 0.43 / 0.39 | win | 2 / 2 |
| map line 1 MiB | vela sparse | rust memmap2 willneed | 6.99 / 6.96 | 4.95 / 4.88 | 1.41 / 1.43 | loss | 1.55 / 1.56 | loss | 2 / 2 |
| map line 1 MiB | vela sparse | rust fs::read | 6.99 / 6.96 | 5.11 / 5.10 | 1.37 / 1.36 | loss | 1.50 / 1.49 | loss | 2 / 2 |
| map line 1 MiB | vela sparse | blood mmap_ro | 6.99 / 6.96 | 5.31 / 5.26 | 1.32 / 1.32 | loss | 1.45 / 1.45 | loss | 2 / 2 |
| map line 1 MiB | vela sparse | blood Fs.read | 6.99 / 6.96 | 5.08 / 5.06 | 1.38 / 1.37 | loss | 1.51 / 1.50 | loss | 2 / 2 |
| map line 1 MiB | vela sparse | rust 1 MiB stream | 6.99 / 6.96 | 5.06 / 5.07 | 1.38 / 1.37 | loss | 1.51 / 1.50 | loss | 2 / 2 |
| map line 16 MiB | vela map | rust memmap2 | 8.18 / 8.05 | 28.85 / 31.42 | 0.28 / 0.26 | win | 0.30 / 0.27 | win | 3 / 2 |
| map line 16 MiB | vela map | rust memmap2 willneed | 8.18 / 8.05 | 5.74 / 5.73 | 1.43 / 1.40 | loss | 1.41 / 1.38 | loss | 3 / 2 |
| map line 16 MiB | vela map | rust fs::read | 8.18 / 8.05 | 8.70 / 8.72 | 0.94 / 0.92 | win | 0.93 / 0.92 | win | 3 / 2 |
| map line 16 MiB | vela map | blood mmap_ro | 8.18 / 8.05 | 6.73 / 6.71 | 1.22 / 1.20 | loss | 1.22 / 1.20 | loss | 3 / 2 |
| map line 16 MiB | vela map | blood Fs.read | 8.18 / 8.05 | 8.71 / 8.78 | 0.94 / 0.92 | win | 0.94 / 0.91 | win | 3 / 2 |
| map line 16 MiB | vela map | rust 1 MiB stream | 8.18 / 8.05 | 6.74 / 6.81 | 1.21 / 1.18 | loss | 1.21 / 1.18 | loss | 3 / 2 |
| map line 16 MiB | vela sparse | rust memmap2 | 9.12 / 9.21 | 28.85 / 31.42 | 0.32 / 0.29 | win | 0.33 / 0.31 | win | 3 / 2 |
| map line 16 MiB | vela sparse | rust memmap2 willneed | 9.12 / 9.21 | 5.74 / 5.73 | 1.59 / 1.61 | loss | 1.56 / 1.57 | loss | 3 / 2 |
| map line 16 MiB | vela sparse | rust fs::read | 9.12 / 9.21 | 8.70 / 8.72 | 1.05 / 1.06 | loss | 1.03 / 1.05 | undecided | 3 / 2 |
| map line 16 MiB | vela sparse | blood mmap_ro | 9.12 / 9.21 | 6.73 / 6.71 | 1.36 / 1.37 | loss | 1.35 / 1.36 | loss | 3 / 2 |
| map line 16 MiB | vela sparse | blood Fs.read | 9.12 / 9.21 | 8.71 / 8.78 | 1.05 / 1.05 | loss | 1.04 / 1.04 | inconclusive | 3 / 2 |
| map line 16 MiB | vela sparse | rust 1 MiB stream | 9.12 / 9.21 | 6.74 / 6.81 | 1.35 / 1.35 | loss | 1.34 / 1.34 | loss | 3 / 2 |
| map line 256 MiB | vela map | rust memmap2 | 11.38 / 11.48 | 52.69 / 56.66 | 0.22 / 0.20 | win (noisy) | 0.23 / 0.22 | win | 3 / 2 |
| map line 256 MiB | vela map | rust memmap2 willneed | 11.38 / 11.48 | 10.20 / 10.19 | 1.12 / 1.13 | loss (noisy) | 1.16 / 1.17 | loss | 3 / 2 |
| map line 256 MiB | vela map | rust fs::read | 11.38 / 11.48 | 27.66 / 27.81 | 0.41 / 0.41 | win (noisy) | 0.41 / 0.41 | win | 3 / 2 |
| map line 256 MiB | vela map | blood mmap_ro | 11.38 / 11.48 | 16.51 / 16.60 | 0.69 / 0.69 | win (noisy) | 0.73 / 0.73 | win | 3 / 2 |
| map line 256 MiB | vela map | blood Fs.read | 11.38 / 11.48 | 42.52 / 42.65 | 0.27 / 0.27 | win (noisy) | 0.27 / 0.27 | win | 3 / 2 |
| map line 256 MiB | vela map | rust 1 MiB stream | 11.38 / 11.48 | 15.82 / 15.93 | 0.72 / 0.72 | win (noisy) | 0.76 / 0.76 | win | 3 / 2 |
| map line 256 MiB | vela sparse | rust memmap2 | 17.55 / 17.64 | 52.69 / 56.66 | 0.33 / 0.31 | win | 0.36 / 0.34 | win | 3 / 2 |
| map line 256 MiB | vela sparse | rust memmap2 willneed | 17.55 / 17.64 | 10.20 / 10.19 | 1.72 / 1.73 | loss | 1.78 / 1.79 | loss | 3 / 2 |
| map line 256 MiB | vela sparse | rust fs::read | 17.55 / 17.64 | 27.66 / 27.81 | 0.63 / 0.63 | win | 0.64 / 0.64 | win | 3 / 2 |
| map line 256 MiB | vela sparse | blood mmap_ro | 17.55 / 17.64 | 16.51 / 16.60 | 1.06 / 1.06 | loss | 1.12 / 1.12 | loss | 3 / 2 |
| map line 256 MiB | vela sparse | blood Fs.read | 17.55 / 17.64 | 42.52 / 42.65 | 0.41 / 0.41 | win | 0.41 / 0.41 | win | 3 / 2 |
| map line 256 MiB | vela sparse | rust 1 MiB stream | 17.55 / 17.64 | 15.82 / 15.93 | 1.11 / 1.11 | loss | 1.17 / 1.16 | loss | 3 / 2 |
| map line 1 GiB | vela map | rust memmap2 | 43.75 / 43.76 | 209.03 / 222.47 | 0.21 / 0.20 | win (noisy) | 0.23 / 0.21 | win | 2 / 2 |
| map line 1 GiB | vela map | rust memmap2 willneed | 43.75 / 43.76 | 38.22 / 37.61 | 1.14 / 1.16 | loss (noisy) | 1.23 / 1.25 | loss | 2 / 2 |
| map line 1 GiB | vela map | rust fs::read | 43.75 / 43.76 | 110.03 / 110.03 | 0.40 / 0.40 | win (noisy) | 0.41 / 0.42 | win | 2 / 2 |
| map line 1 GiB | vela map | blood mmap_ro | 43.75 / 43.76 | 64.19 / 64.03 | 0.68 / 0.68 | win (noisy) | 0.74 / 0.74 | win | 2 / 2 |
| map line 1 GiB | vela map | blood Fs.read | 43.75 / 43.76 | 160.05 / 160.04 | 0.27 / 0.27 | win (noisy) | 0.28 / 0.29 | win | 2 / 2 |
| map line 1 GiB | vela map | rust 1 MiB stream | 43.75 / 43.76 | 60.38 / 60.26 | 0.72 / 0.73 | win (noisy) | 0.78 / 0.78 | win | 2 / 2 |
| map line 1 GiB | vela sparse | rust memmap2 | 70.03 / 70.03 | 209.03 / 222.47 | 0.34 / 0.31 | win | 0.35 / 0.32 | win | 2 / 2 |
| map line 1 GiB | vela sparse | rust memmap2 willneed | 70.03 / 70.03 | 38.22 / 37.61 | 1.83 / 1.86 | loss | 1.86 / 1.89 | loss | 2 / 2 |
| map line 1 GiB | vela sparse | rust fs::read | 70.03 / 70.03 | 110.03 / 110.03 | 0.64 / 0.64 | win | 0.62 / 0.63 | win | 2 / 2 |
| map line 1 GiB | vela sparse | blood mmap_ro | 70.03 / 70.03 | 64.19 / 64.03 | 1.09 / 1.09 | loss | 1.12 / 1.12 | loss | 2 / 2 |
| map line 1 GiB | vela sparse | blood Fs.read | 70.03 / 70.03 | 160.05 / 160.04 | 0.44 / 0.44 | win | 0.43 / 0.43 | win | 2 / 2 |
| map line 1 GiB | vela sparse | rust 1 MiB stream | 70.03 / 70.03 | 60.38 / 60.26 | 1.16 / 1.16 | loss | 1.19 / 1.19 | loss | 2 / 2 |
| map one 1 MiB | vela map | rust memmap2 | 4.44 / 4.49 | 2.16 / 2.26 | 2.06 / 1.98 | loss | 2.25 / 2.16 | loss | 2 / 2 |
| map one 1 MiB | vela map | rust memmap2 willneed | 4.44 / 4.49 | 3.94 / 4.03 | 1.13 / 1.11 | loss | 1.32 / 1.30 | loss | 2 / 2 |
| map one 1 MiB | vela map | rust fs::read | 4.44 / 4.49 | 4.24 / 4.29 | 1.05 / 1.05 | loss | 1.23 / 1.23 | loss | 2 / 2 |
| map one 1 MiB | vela map | blood mmap_ro | 4.44 / 4.49 | 2.19 / 2.30 | 2.03 / 1.95 | loss | 2.22 / 2.13 | loss | 2 / 2 |
| map one 1 MiB | vela map | blood Fs.read | 4.44 / 4.49 | 4.23 / 4.28 | 1.05 / 1.05 | loss | 1.23 / 1.23 | loss | 2 / 2 |
| map one 1 MiB | vela sparse | rust memmap2 | 2.18 / 2.20 | 2.16 / 2.26 | 1.01 / 0.97 | tie | 1.09 / 1.06 | loss | 2 / 2 |
| map one 1 MiB | vela sparse | rust memmap2 willneed | 2.18 / 2.20 | 3.94 / 4.03 | 0.55 / 0.55 | win | 0.64 / 0.64 | win | 2 / 2 |
| map one 1 MiB | vela sparse | rust fs::read | 2.18 / 2.20 | 4.24 / 4.29 | 0.51 / 0.51 | win | 0.60 / 0.60 | win | 2 / 2 |
| map one 1 MiB | vela sparse | blood mmap_ro | 2.18 / 2.20 | 2.19 / 2.30 | 1.00 / 0.95 | undecided | 1.08 / 1.05 | loss | 2 / 2 |
| map one 1 MiB | vela sparse | blood Fs.read | 2.18 / 2.20 | 4.23 / 4.28 | 0.52 / 0.51 | win | 0.60 / 0.61 | win | 2 / 2 |
| map one 16 MiB | vela map | rust memmap2 | 4.96 / 4.94 | 1.18 / 1.19 | 4.19 / 4.15 | loss (noisy) | 3.48 / 3.44 | loss | 2 / 2 |
| map one 16 MiB | vela map | rust memmap2 willneed | 4.96 / 4.94 | 4.16 / 4.18 | 1.19 / 1.18 | loss | 1.19 / 1.19 | loss | 2 / 2 |
| map one 16 MiB | vela map | rust fs::read | 4.96 / 4.94 | 7.32 / 7.26 | 0.68 / 0.68 | win | 0.69 / 0.69 | win | 2 / 2 |
| map one 16 MiB | vela map | blood mmap_ro | 4.96 / 4.94 | 1.28 / 1.27 | 3.86 / 3.90 | loss (noisy) | 3.24 / 3.27 | loss | 2 / 2 |
| map one 16 MiB | vela map | blood Fs.read | 4.96 / 4.94 | 7.33 / 7.31 | 0.68 / 0.68 | win | 0.69 / 0.68 | win | 2 / 2 |
| map one 16 MiB | vela sparse | rust memmap2 | 1.17 / 1.18 | 1.18 / 1.19 | 0.99 / 0.99 | tie (noisy) | 1.03 / 1.02 | tie | 2 / 2 |
| map one 16 MiB | vela sparse | rust memmap2 willneed | 1.17 / 1.18 | 4.16 / 4.18 | 0.28 / 0.28 | win (noisy) | 0.35 / 0.35 | win | 2 / 2 |
| map one 16 MiB | vela sparse | rust fs::read | 1.17 / 1.18 | 7.32 / 7.26 | 0.16 / 0.16 | win (noisy) | 0.20 / 0.20 | win | 2 / 2 |
| map one 16 MiB | vela sparse | blood mmap_ro | 1.17 / 1.18 | 1.28 / 1.27 | 0.91 / 0.93 | inconclusive (noisy) | 0.96 / 0.97 | undecided | 2 / 2 |
| map one 16 MiB | vela sparse | blood Fs.read | 1.17 / 1.18 | 7.33 / 7.31 | 0.16 / 0.16 | win (noisy) | 0.20 / 0.20 | win | 2 / 2 |
| map one 256 MiB | vela map | rust memmap2 | 6.16 / 6.19 | 1.02 / 1.01 | 6.06 / 6.10 | loss (noisy) | 4.97 / 5.04 | loss | 2 / 2 |
| map one 256 MiB | vela map | rust memmap2 willneed | 6.16 / 6.19 | 6.33 / 6.28 | 0.97 / 0.99 | tie (noisy) | 1.04 / 1.05 | inconclusive | 2 / 2 |
| map one 256 MiB | vela map | rust fs::read | 6.16 / 6.19 | 24.39 / 24.53 | 0.25 / 0.25 | win (noisy) | 0.26 / 0.26 | win | 2 / 2 |
| map one 256 MiB | vela map | blood mmap_ro | 6.16 / 6.19 | 1.23 / 1.23 | 5.01 / 5.01 | loss (noisy) | 4.22 / 4.24 | loss | 2 / 2 |
| map one 256 MiB | vela map | blood Fs.read | 6.16 / 6.19 | 40.02 / 40.02 | 0.15 / 0.15 | win (noisy) | 0.16 / 0.16 | win | 2 / 2 |
| map one 256 MiB | vela sparse | rust memmap2 | 1.17 / 1.13 | 1.02 / 1.01 | 1.15 / 1.11 | inconclusive (noisy) | 1.17 / 1.13 | inconclusive | 2 / 2 |
| map one 256 MiB | vela sparse | rust memmap2 willneed | 1.17 / 1.13 | 6.33 / 6.28 | 0.18 / 0.18 | win (noisy) | 0.24 / 0.24 | win | 2 / 2 |
| map one 256 MiB | vela sparse | rust fs::read | 1.17 / 1.13 | 24.39 / 24.53 | 0.05 / 0.05 | win (noisy) | 0.06 / 0.06 | win | 2 / 2 |
| map one 256 MiB | vela sparse | blood mmap_ro | 1.17 / 1.13 | 1.23 / 1.23 | 0.95 / 0.91 | inconclusive (noisy) | 0.99 / 0.95 | undecided | 2 / 2 |
| map one 256 MiB | vela sparse | blood Fs.read | 1.17 / 1.13 | 40.02 / 40.02 | 0.03 / 0.03 | win (noisy) | 0.04 / 0.04 | win | 2 / 2 |
| map one 1 GiB | vela map | rust memmap2 | 22.89 / 22.69 | 1.20 / 1.24 | 19.15 / 18.26 | loss (noisy) | 15.35 / 14.63 | loss | 2 / 2 |
| map one 1 GiB | vela map | rust memmap2 willneed | 22.89 / 22.69 | 23.74 / 23.12 | 0.96 / 0.98 | undecided (noisy) | 1.06 / 1.07 | inconclusive | 2 / 2 |
| map one 1 GiB | vela map | rust fs::read | 22.89 / 22.69 | 100.02 / 100.02 | 0.23 / 0.23 | win (noisy) | 0.25 / 0.25 | win | 2 / 2 |
| map one 1 GiB | vela map | blood mmap_ro | 22.89 / 22.69 | 2.58 / 2.49 | 8.86 / 9.10 | loss (noisy) | 8.35 / 8.46 | loss | 2 / 2 |
| map one 1 GiB | vela map | blood Fs.read | 22.89 / 22.69 | 150.10 / 150.02 | 0.15 / 0.15 | win (noisy) | 0.16 / 0.16 | win | 2 / 2 |
| map one 1 GiB | vela sparse | rust memmap2 | 2.48 / 2.42 | 1.20 / 1.24 | 2.07 / 1.94 | loss (noisy) | 1.82 / 1.69 | loss | 2 / 2 |
| map one 1 GiB | vela sparse | rust memmap2 willneed | 2.48 / 2.42 | 23.74 / 23.12 | 0.10 / 0.10 | win (noisy) | 0.12 / 0.12 | win | 2 / 2 |
| map one 1 GiB | vela sparse | rust fs::read | 2.48 / 2.42 | 100.02 / 100.02 | 0.02 / 0.02 | win (noisy) | 0.03 / 0.03 | win | 2 / 2 |
| map one 1 GiB | vela sparse | blood mmap_ro | 2.48 / 2.42 | 2.58 / 2.49 | 0.96 / 0.97 | inconclusive (noisy) | 0.99 / 0.97 | tie | 2 / 2 |
| map one 1 GiB | vela sparse | blood Fs.read | 2.48 / 2.42 | 150.10 / 150.02 | 0.02 / 0.02 | win (noisy) | 0.02 / 0.02 | win | 2 / 2 |
| map sum 256 MiB | vela map | rust memmap2 | 10.18 / 10.02 | 18.26 / 18.32 | 0.56 / 0.55 | win | 0.61 / 0.58 | win | 2 / 2 |
| map sum 256 MiB | vela map | rust memmap2 willneed | 10.18 / 10.02 | 11.20 / 11.12 | 0.91 / 0.90 | win | 0.97 / 0.95 | undecided | 2 / 2 |
| map sum 256 MiB | vela map | rust fs::read | 10.18 / 10.02 | 30.03 / 30.02 | 0.34 / 0.33 | win | 0.36 / 0.35 | win | 2 / 2 |
| map sum 256 MiB | vela map | blood mmap_ro | 10.18 / 10.02 | 24.37 / 24.49 | 0.42 / 0.41 | win | 0.46 / 0.44 | win | 2 / 2 |
| map sum 256 MiB | vela map | blood Fs.read | 10.18 / 10.02 | 52.02 / 51.71 | 0.20 / 0.19 | win | 0.20 / 0.20 | win | 2 / 2 |
| map sum 256 MiB | vela map | rust 1 MiB stream | 10.18 / 10.02 | 18.15 / 18.16 | 0.56 / 0.55 | win | 0.61 / 0.59 | win | 2 / 2 |
| map sum 256 MiB | vela sparse | rust memmap2 | 17.51 / 17.50 | 18.26 / 18.32 | 0.96 / 0.95 | win | 1.01 / 1.01 | tie | 2 / 2 |
| map sum 256 MiB | vela sparse | rust memmap2 willneed | 17.51 / 17.50 | 11.20 / 11.12 | 1.56 / 1.57 | loss | 1.63 / 1.64 | loss | 2 / 2 |
| map sum 256 MiB | vela sparse | rust fs::read | 17.51 / 17.50 | 30.03 / 30.02 | 0.58 / 0.58 | win | 0.60 / 0.61 | win | 2 / 2 |
| map sum 256 MiB | vela sparse | blood mmap_ro | 17.51 / 17.50 | 24.37 / 24.49 | 0.72 / 0.71 | win | 0.76 / 0.76 | win | 2 / 2 |
| map sum 256 MiB | vela sparse | blood Fs.read | 17.51 / 17.50 | 52.02 / 51.71 | 0.34 / 0.34 | win | 0.34 / 0.34 | win | 2 / 2 |
| map sum 256 MiB | vela sparse | rust 1 MiB stream | 17.51 / 17.50 | 18.15 / 18.16 | 0.96 / 0.96 | win | 1.02 / 1.02 | tie | 2 / 2 |

## Lines, blocks and output in constant space

### Native programs, stream

| Case | Vela | Rival | Vela CPU ms | Rival CPU ms | CPU ratio | CPU verdict | Wall ratio | Wall verdict | Load |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | --- | ---: |
| count lines 50MB | vela | rust std | 8.78 / 8.67 | 18.59 / 18.57 | 0.47 / 0.47 | win (noisy) | 0.49 / 0.48 | win | 3 / 3 |
| count lines 50MB | vela | rust tuned | 8.78 / 8.67 | 4.50 / 4.39 | 1.95 / 1.98 | loss (noisy) | 1.86 / 1.88 | loss | 3 / 3 |
| count lines 50MB | vela | blood std | 8.78 / 8.67 | 20.68 / 20.65 | 0.42 / 0.42 | win (noisy) | 0.44 / 0.44 | win | 3 / 3 |
| count lines 50MB | vela | blood tuned | 8.78 / 8.67 | 4.21 / 4.10 | 2.09 / 2.12 | loss (noisy) | 1.95 / 2.00 | loss | 3 / 3 |
| count lines 50MB | vela blocks | rust std | 53.43 / 53.41 | 18.59 / 18.57 | 2.87 / 2.88 | loss (noisy) | 2.82 / 2.83 | loss | 3 / 3 |
| count lines 50MB | vela blocks | rust tuned | 53.43 / 53.41 | 4.50 / 4.39 | 11.87 / 12.17 | loss (noisy) | 10.73 / 10.98 | loss | 3 / 3 |
| count lines 50MB | vela blocks | blood std | 53.43 / 53.41 | 20.68 / 20.65 | 2.58 / 2.59 | loss (noisy) | 2.54 / 2.55 | loss | 3 / 3 |
| count lines 50MB | vela blocks | blood tuned | 53.43 / 53.41 | 4.21 / 4.10 | 12.70 / 13.04 | loss (noisy) | 11.28 / 11.67 | loss | 3 / 3 |
| count lines 1GB | vela | rust std | 166.9 / 166.7 | 369.4 / 369.2 | 0.45 / 0.45 | win (noisy) | 0.45 / 0.45 | win | 3 / 3 |
| count lines 1GB | vela | rust tuned | 166.87 / 166.74 | 74.63 / 74.55 | 2.24 / 2.24 | loss (noisy) | 2.22 / 2.23 | loss | 3 / 3 |
| count lines 1GB | vela | blood std | 166.9 / 166.7 | 415.0 / 415.0 | 0.40 / 0.40 | win (noisy) | 0.40 / 0.40 | win | 3 / 3 |
| count lines 1GB | vela | blood tuned | 166.87 / 166.74 | 67.65 / 67.60 | 2.47 / 2.47 | loss (noisy) | 2.45 / 2.45 | loss | 3 / 3 |
| count lines 1GB | vela blocks | rust std | 1013.9 / 1012.0 | 369.4 / 369.2 | 2.74 / 2.74 | loss (noisy) | 2.74 / 2.74 | loss | 3 / 3 |
| count lines 1GB | vela blocks | rust tuned | 1013.90 / 1011.97 | 74.63 / 74.55 | 13.59 / 13.58 | loss (noisy) | 13.47 / 13.46 | loss | 3 / 3 |
| count lines 1GB | vela blocks | blood std | 1013.9 / 1012.0 | 415.0 / 415.0 | 2.44 / 2.44 | loss (noisy) | 2.44 / 2.44 | loss | 3 / 3 |
| count lines 1GB | vela blocks | blood tuned | 1013.90 / 1011.97 | 67.65 / 67.60 | 14.99 / 14.97 | loss (noisy) | 14.85 / 14.84 | loss | 3 / 3 |
| sum column | vela | rust std | 57.31 / 57.27 | 58.91 / 58.77 | 0.97 / 0.97 | tie | 0.97 / 0.97 | tie | 3 / 2 |
| sum column | vela | rust tuned | 57.31 / 57.27 | 46.07 / 46.00 | 1.24 / 1.24 | loss | 1.24 / 1.24 | loss | 3 / 2 |
| sum column | vela | blood std | 57.31 / 57.27 | 69.79 / 69.56 | 0.82 / 0.82 | win | 0.82 / 0.83 | win | 3 / 2 |
| sum column | vela | blood tuned | 57.31 / 57.27 | 45.08 / 45.14 | 1.27 / 1.27 | loss | 1.27 / 1.27 | loss | 3 / 2 |
| sum column | vela blocks | rust std | 48.46 / 48.42 | 58.91 / 58.77 | 0.82 / 0.82 | win | 0.83 / 0.83 | win | 3 / 2 |
| sum column | vela blocks | rust tuned | 48.46 / 48.42 | 46.07 / 46.00 | 1.05 / 1.05 | loss | 1.05 / 1.05 | loss | 3 / 2 |
| sum column | vela blocks | blood std | 48.46 / 48.42 | 69.79 / 69.56 | 0.69 / 0.70 | win | 0.70 / 0.70 | win | 3 / 2 |
| sum column | vela blocks | blood tuned | 48.46 / 48.42 | 45.08 / 45.14 | 1.07 / 1.07 | loss | 1.07 / 1.07 | loss | 3 / 2 |
| filter lines | vela | rust std | 20.17 / 20.11 | 45.19 / 45.27 | 0.45 / 0.44 | win | 0.45 / 0.45 | win | 3 / 3 |
| filter lines | vela | rust tuned | 20.17 / 20.11 | 21.14 / 21.12 | 0.95 / 0.95 | win | 0.96 / 0.95 | win | 3 / 3 |
| filter lines | vela | blood std | 20.17 / 20.11 | 63.95 / 63.97 | 0.32 / 0.31 | win | 0.32 / 0.32 | win | 3 / 3 |
| filter lines | vela | blood tuned | 20.17 / 20.11 | 37.11 / 37.07 | 0.54 / 0.54 | win | 0.55 / 0.55 | win | 3 / 3 |
| filter lines | vela blocks | rust std | 11.45 / 11.43 | 45.19 / 45.27 | 0.25 / 0.25 | win | 0.26 / 0.26 | win | 3 / 3 |
| filter lines | vela blocks | rust tuned | 11.45 / 11.43 | 21.14 / 21.12 | 0.54 / 0.54 | win | 0.56 / 0.55 | win | 3 / 3 |
| filter lines | vela blocks | blood std | 11.45 / 11.43 | 63.95 / 63.97 | 0.18 / 0.18 | win | 0.19 / 0.19 | win | 3 / 3 |
| filter lines | vela blocks | blood tuned | 11.45 / 11.43 | 37.11 / 37.07 | 0.31 / 0.31 | win | 0.32 / 0.32 | win | 3 / 3 |
| copy file | vela | rust std | 1.29 / 1.28 | 1.35 / 1.34 | 0.96 / 0.95 | inconclusive | 0.99 / 0.97 | undecided | 2 / 3 |
| copy file | vela | rust tuned | 1.29 / 1.28 | 10.27 / 10.18 | 0.13 / 0.13 | win | 0.15 / 0.15 | win | 2 / 3 |
| copy file | vela | blood std | 1.29 / 1.28 | 1.51 / 1.52 | 0.85 / 0.84 | win | 0.90 / 0.88 | win | 2 / 3 |
| copy to stdout | vela | rust std | 10.08 / 10.22 | 36.37 / 36.14 | 0.28 / 0.28 | win | 0.31 / 0.32 | win | 2 / 3 |
| copy to stdout | vela | rust tuned | 10.08 / 10.22 | 10.26 / 10.24 | 0.98 / 1.00 | tie | 0.98 / 1.00 | tie | 2 / 3 |
| emit short lines | vela | rust tuned | 20.20 / 19.80 | 23.45 / 23.42 | 0.86 / 0.85 | win | 0.87 / 0.86 | win | 2 / 3 |
| emit short lines | vela | blood std | 20.20 / 19.80 | 18.77 / 18.64 | 1.08 / 1.06 | loss | 1.08 / 1.06 | undecided | 2 / 3 |
| print short lines | vela print | rust std | 138.8 / 139.1 | 136.4 / 137.2 | 1.02 / 1.01 | tie | 1.02 / 1.01 | tie | 2 / 3 |
| print short lines | vela print | blood std | 138.79 / 139.15 | 1.39 / 1.37 | 99.82 / 101.46 | loss | 74.96 / 76.39 | loss | 2 / 3 |

### Whole tools, stream

| Case | Vela | Rival | Vela CPU ms | Rival CPU ms | CPU ratio | CPU verdict | Wall ratio | Wall verdict | Load |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | --- | ---: |
| count lines 50MB | vela | wc -l | 8.78 / 8.67 | 40.92 / 40.83 | 0.21 / 0.21 | win (noisy) | 0.23 / 0.22 | win | 3 / 3 |
| count lines 50MB | vela blocks | wc -l | 53.43 / 53.41 | 40.92 / 40.83 | 1.31 / 1.31 | loss (noisy) | 1.31 / 1.31 | loss | 3 / 3 |
| count lines 1GB | vela | wc -l | 166.9 / 166.7 | 854.4 / 854.3 | 0.20 / 0.20 | win (noisy) | 0.20 / 0.20 | win | 3 / 3 |
| count lines 1GB | vela blocks | wc -l | 1013.9 / 1012.0 | 854.4 / 854.3 | 1.19 / 1.18 | loss (noisy) | 1.19 / 1.18 | loss | 3 / 3 |
| filter lines | vela | BSD grep -F | 20.17 / 20.11 | 275.14 / 275.01 | 0.07 / 0.07 | win | 0.08 / 0.08 | win | 3 / 3 |
| filter lines | vela blocks | BSD grep -F | 11.45 / 11.43 | 275.14 / 275.01 | 0.04 / 0.04 | win | 0.04 / 0.04 | win | 3 / 3 |
| copy to stdout | vela | cat | 10.08 / 10.22 | 9.89 / 9.85 | 1.02 / 1.04 | undecided | 1.06 / 1.07 | undecided | 2 / 3 |

## Byte and substring search in memory

### Native programs, search

| Case | Vela | Rival | Vela CPU ms | Rival CPU ms | CPU ratio | CPU verdict | Wall ratio | Wall verdict | Load |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | --- | ---: |
| search: one rare byte | vela | rust memchr | 4.76 / 4.72 | 4.86 / 4.83 | 0.98 / 0.98 | tie | 0.99 / 0.98 | tie | 2 / 3 |
| search: one rare byte | vela | rust std | 4.76 / 4.72 | 135.57 / 135.53 | 0.04 / 0.03 | win | 0.04 / 0.04 | win | 2 / 3 |
| search: one rare byte | vela | blood | 4.76 / 4.72 | 5.06 / 5.02 | 0.94 / 0.94 | win | 0.95 / 0.95 | win | 2 / 3 |
| search: one common byte | vela | rust memchr | 11.17 / 11.14 | 12.30 / 12.33 | 0.91 / 0.90 | win | 0.91 / 0.91 | win | 2 / 2 |
| search: one common byte | vela | rust std | 11.17 / 11.14 | 17.77 / 17.74 | 0.63 / 0.63 | win | 0.64 / 0.64 | win | 2 / 2 |
| search: one common byte | vela | blood | 11.17 / 11.14 | 10.02 / 10.02 | 1.11 / 1.11 | loss | 1.12 / 1.12 | loss | 2 / 2 |
| search: newlines | vela | rust memchr | 10.02 / 10.02 | 10.02 / 10.02 | 1.00 / 1.00 | tie | 0.99 / 1.00 | tie | 2 / 2 |
| search: newlines | vela | rust std | 10.02 / 10.02 | 22.74 / 22.72 | 0.44 / 0.44 | win | 0.44 / 0.45 | win | 2 / 2 |
| search: newlines | vela | blood | 10.02 / 10.02 | 9.47 / 9.46 | 1.06 / 1.06 | loss | 1.03 / 1.03 | undecided | 2 / 2 |
| search: two bytes | vela | rust memchr | 4.83 / 4.79 | 4.71 / 4.70 | 1.03 / 1.02 | tie | 1.02 / 1.02 | tie | 2 / 2 |
| search: two bytes | vela | rust std | 4.83 / 4.79 | 18.00 / 17.93 | 0.27 / 0.27 | win | 0.29 / 0.29 | win | 2 / 2 |
| search: two bytes | vela | blood | 4.83 / 4.79 | 12.89 / 12.90 | 0.37 / 0.37 | win | 0.41 / 0.40 | win | 2 / 2 |
| search: short word | vela | rust memchr | 5.90 / 5.90 | 5.37 / 5.40 | 1.10 / 1.09 | loss | 1.10 / 1.09 | loss | 2 / 2 |
| search: short word | vela | rust std | 5.90 / 5.90 | 21.56 / 21.53 | 0.27 / 0.27 | win | 0.30 / 0.30 | win | 2 / 2 |
| search: short word | vela | blood | 5.90 / 5.90 | 13.90 / 13.92 | 0.42 / 0.42 | win | 0.45 / 0.45 | win | 2 / 2 |
| search: declarations | vela | rust memchr | 5.68 / 5.65 | 6.27 / 6.25 | 0.91 / 0.90 | win | 0.92 / 0.92 | win | 2 / 2 |
| search: declarations | vela | rust std | 5.68 / 5.65 | 81.50 / 81.55 | 0.07 / 0.07 | win | 0.08 / 0.08 | win | 2 / 2 |
| search: declarations | vela | blood | 5.68 / 5.65 | 17.70 / 17.71 | 0.32 / 0.32 | win | 0.34 / 0.34 | win | 2 / 2 |
| search: rare word | vela | rust memchr | 5.08 / 5.09 | 5.76 / 5.77 | 0.88 / 0.88 | win | 0.90 / 0.90 | win | 2 / 2 |
| search: rare word | vela | rust std | 5.08 / 5.09 | 33.22 / 33.01 | 0.15 / 0.15 | win | 0.17 / 0.17 | win | 2 / 2 |
| search: rare word | vela | blood | 5.08 / 5.09 | 26.34 / 26.40 | 0.19 / 0.19 | win | 0.21 / 0.21 | win | 2 / 2 |
| search: no match, 8 bytes | vela | rust memchr | 5.07 / 5.08 | 5.76 / 5.78 | 0.88 / 0.88 | win | 0.90 / 0.90 | win | 2 / 2 |
| search: no match, 8 bytes | vela | rust std | 5.07 / 5.08 | 46.35 / 46.36 | 0.11 / 0.11 | win | 0.12 / 0.12 | win | 2 / 2 |
| search: no match, 8 bytes | vela | blood | 5.07 / 5.08 | 18.09 / 18.12 | 0.28 / 0.28 | win | 0.31 / 0.31 | win | 2 / 2 |
| search: no match, common letters | vela | rust memchr | 5.55 / 5.54 | 6.41 / 6.38 | 0.87 / 0.87 | win | 0.88 / 0.88 | win | 2 / 2 |
| search: no match, common letters | vela | rust std | 5.55 / 5.54 | 63.50 / 63.52 | 0.09 / 0.09 | win | 0.10 / 0.10 | win | 2 / 2 |
| search: no match, common letters | vela | blood | 5.55 / 5.54 | 18.90 / 18.92 | 0.29 / 0.29 | win | 0.32 / 0.32 | win | 2 / 2 |
| search: no match, 32 bytes | vela | rust memchr | 5.13 / 5.12 | 5.87 / 5.81 | 0.87 / 0.88 | win | 0.89 / 0.90 | win | 2 / 3 |
| search: no match, 32 bytes | vela | rust std | 5.13 / 5.12 | 36.56 / 36.54 | 0.14 / 0.14 | win | 0.15 / 0.16 | win | 2 / 3 |
| search: no match, 32 bytes | vela | blood | 5.13 / 5.12 | 17.14 / 17.12 | 0.30 / 0.30 | win | 0.32 / 0.33 | win | 2 / 3 |
| search: no match, 64 bytes | vela | rust memchr | 5.15 / 5.14 | 5.69 / 5.64 | 0.91 / 0.91 | win | 0.92 / 0.92 | win | 2 / 3 |
| search: no match, 64 bytes | vela | rust std | 5.15 / 5.14 | 27.97 / 27.92 | 0.18 / 0.18 | win | 0.20 / 0.20 | win | 2 / 3 |
| search: no match, 64 bytes | vela | blood | 5.15 / 5.14 | 17.10 / 17.09 | 0.30 / 0.30 | win | 0.33 / 0.33 | win | 2 / 3 |
| search: every line, 7 bytes | vela | rust memchr | 7.64 / 7.63 | 7.56 / 7.55 | 1.01 / 1.01 | tie | 1.01 / 1.01 | tie | 2 / 3 |
| search: every line, 7 bytes | vela | rust std | 7.64 / 7.63 | 17.26 / 17.29 | 0.44 / 0.44 | win | 0.46 / 0.46 | win | 2 / 3 |
| search: every line, 7 bytes | vela | blood | 7.64 / 7.63 | 20.41 / 20.41 | 0.37 / 0.37 | win | 0.39 / 0.39 | win | 2 / 3 |
| search: every line, 1 byte | vela | rust memchr | 7.64 / 7.68 | 7.52 / 7.57 | 1.01 / 1.02 | tie | 1.02 / 1.02 | tie | 2 / 3 |
| search: every line, 1 byte | vela | rust std | 7.64 / 7.68 | 13.24 / 13.24 | 0.58 / 0.58 | win | 0.60 / 0.60 | win | 2 / 3 |
| search: every line, 1 byte | vela | blood | 7.64 / 7.68 | 6.95 / 7.01 | 1.10 / 1.10 | loss | 1.09 / 1.09 | loss | 2 / 3 |
| search: one line in six | vela | rust memchr | 6.06 / 6.18 | 6.03 / 6.12 | 1.01 / 1.01 | tie | 1.01 / 1.01 | tie | 2 / 3 |
| search: one line in six | vela | rust std | 6.06 / 6.18 | 20.86 / 20.86 | 0.29 / 0.30 | win | 0.31 / 0.32 | win | 2 / 3 |
| search: one line in six | vela | blood | 6.06 / 6.18 | 16.18 / 16.20 | 0.37 / 0.38 | win | 0.40 / 0.40 | win | 2 / 3 |
| search: blocks of 64 | vela | rust memchr | 8.42 / 8.48 | 5.17 / 5.24 | 1.63 / 1.62 | loss | 1.57 / 1.57 | loss | 2 / 3 |
| search: blocks of 64 | vela | blood | 8.42 / 8.48 | 14.21 / 14.26 | 0.59 / 0.59 | win | 0.61 / 0.62 | win | 2 / 3 |
| search: blocks of 256 | vela | rust memchr | 6.83 / 6.87 | 5.50 / 5.54 | 1.24 / 1.24 | loss | 1.22 / 1.22 | loss | 2 / 3 |
| search: blocks of 256 | vela | blood | 6.83 / 6.87 | 14.81 / 14.84 | 0.46 / 0.46 | win | 0.49 / 0.49 | win | 2 / 3 |
| search: blocks of 4096 | vela | rust memchr | 5.34 / 5.35 | 6.25 / 6.28 | 0.86 / 0.85 | win | 0.87 / 0.87 | win | 2 / 3 |
| search: blocks of 4096 | vela | blood | 5.34 / 5.35 | 17.51 / 17.57 | 0.31 / 0.30 | win | 0.33 / 0.33 | win | 2 / 3 |
| search: runs, 32 bytes | vela | rust memchr | 2.28 / 2.23 | 2.51 / 2.48 | 0.91 / 0.90 | win | 0.93 / 0.91 | win | 2 / 3 |
| search: runs, 32 bytes | vela | rust std | 2.28 / 2.23 | 22.99 / 22.99 | 0.10 / 0.10 | win | 0.12 / 0.12 | win | 2 / 3 |
| search: runs, 32 bytes | vela | blood | 2.28 / 2.23 | 5.38 / 5.35 | 0.42 / 0.42 | win | 0.48 / 0.47 | win | 2 / 3 |
| search: runs, 101 bytes | vela | rust memchr | 4.23 / 4.27 | 2.47 / 2.49 | 1.71 / 1.71 | loss | 1.59 / 1.61 | loss | 2 / 3 |
| search: runs, 101 bytes | vela | rust std | 4.23 / 4.27 | 25.90 / 25.75 | 0.16 / 0.17 | win | 0.18 / 0.18 | win | 2 / 3 |
| search: runs, 101 bytes | vela | blood | 4.23 / 4.27 | 5.37 / 5.35 | 0.79 / 0.80 | win | 0.80 / 0.82 | win | 2 / 3 |
| search: almost runs, 201 bytes | vela | rust memchr | 3.19 / 3.18 | 1.98 / 1.96 | 1.61 / 1.63 | loss | 1.51 / 1.52 | loss | 2 / 3 |
| search: almost runs, 201 bytes | vela | rust std | 3.19 / 3.18 | 12.21 / 12.25 | 0.26 / 0.26 | win | 0.29 / 0.29 | win | 2 / 3 |
| search: almost runs, 201 bytes | vela | blood | 3.19 / 3.18 | 3.13 / 3.14 | 1.02 / 1.01 | tie | 1.02 / 1.02 | tie | 2 / 3 |
| search: count newlines | vela | rust memchr | 5.35 / 5.34 | 7.97 / 7.97 | 0.67 / 0.67 | win | 0.69 / 0.70 | win | 2 / 3 |
| search: count newlines | vela | rust std | 5.35 / 5.34 | 41.98 / 41.99 | 0.13 / 0.13 | win | 0.14 / 0.14 | win | 2 / 3 |
| search: count newlines | vela | blood | 5.35 / 5.34 | 5.44 / 5.48 | 0.98 / 0.97 | tie | 0.99 / 0.98 | tie | 2 / 3 |
| search: line numbers | vela | rust memchr | 19.03 / 19.01 | 24.51 / 24.39 | 0.78 / 0.78 | win | 0.78 / 0.79 | win | 2 / 3 |
| search: newlines backward | vela | rust memchr | 14.40 / 14.44 | 16.08 / 16.08 | 0.90 / 0.90 | win | 0.90 / 0.90 | win | 2 / 3 |
| search: line lengths | vela | rust memchr | 22.49 / 22.49 | 36.84 / 36.77 | 0.61 / 0.61 | win | 0.62 / 0.62 | win | 2 / 3 |
| search: line lengths | vela | rust std | 22.49 / 22.49 | 62.49 / 62.45 | 0.36 / 0.36 | win | 0.37 / 0.37 | win | 2 / 3 |
| search: equal blocks of 20 | vela | rust std | 13.07 / 13.06 | 3.56 / 3.53 | 3.67 / 3.70 | loss | 3.37 / 3.41 | loss | 2 / 3 |
| search: equal blocks of 20 | vela | blood | 13.07 / 13.06 | 2.25 / 2.25 | 5.80 / 5.81 | loss | 4.98 / 5.01 | loss | 2 / 3 |
| search: equal blocks of 4000 | vela | rust std | 3.53 / 3.50 | 4.34 / 4.31 | 0.81 / 0.81 | win | 0.84 / 0.84 | win | 2 / 3 |
| search: equal blocks of 4000 | vela | blood | 3.53 / 3.50 | 3.23 / 3.23 | 1.09 / 1.08 | loss | 1.09 / 1.09 | loss | 2 / 3 |
| search: contains, no match | vela | rust memchr | 6.89 / 6.83 | 6.37 / 6.36 | 1.08 / 1.07 | loss | 1.09 / 1.08 | loss | 2 / 3 |
| search: contains, no match | vela | rust std | 6.89 / 6.83 | 10.90 / 10.82 | 0.63 / 0.63 | win | 0.66 / 0.66 | win | 2 / 3 |
| search: contains, no match | vela | blood | 6.89 / 6.83 | 18.95 / 18.92 | 0.36 / 0.36 | win | 0.39 / 0.39 | win | 2 / 3 |

### Libraries in another language, search

| Case | Vela | Rival | Vela CPU ms | Rival CPU ms | CPU ratio | CPU verdict | Wall ratio | Wall verdict | Load |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | --- | ---: |
| search: one rare byte | vela | C libc | 4.76 / 4.72 | 6.20 / 6.25 | 0.77 / 0.75 | win | 0.79 / 0.78 | win | 2 / 3 |
| search: one common byte | vela | C libc | 11.17 / 11.14 | 13.18 / 13.20 | 0.85 / 0.84 | win | 0.86 / 0.85 | win | 2 / 2 |
| search: newlines | vela | C libc | 10.02 / 10.02 | 9.64 / 9.60 | 1.04 / 1.04 | undecided | 1.01 / 1.02 | tie | 2 / 2 |
| search: two bytes | vela | C libc | 4.83 / 4.79 | 38.76 / 38.59 | 0.12 / 0.12 | win | 0.14 / 0.14 | win | 2 / 2 |
| search: short word | vela | C libc | 5.90 / 5.90 | 26.93 / 26.93 | 0.22 / 0.22 | win | 0.24 / 0.24 | win | 2 / 2 |
| search: declarations | vela | C libc | 5.68 / 5.65 | 79.00 / 79.02 | 0.07 / 0.07 | win | 0.08 / 0.08 | win | 2 / 2 |
| search: rare word | vela | C libc | 5.08 / 5.09 | 80.58 / 80.60 | 0.06 / 0.06 | win | 0.07 / 0.07 | win | 2 / 2 |
| search: no match, 8 bytes | vela | C libc | 5.07 / 5.08 | 80.83 / 80.92 | 0.06 / 0.06 | win | 0.07 / 0.07 | win | 2 / 2 |
| search: no match, common letters | vela | C libc | 5.55 / 5.54 | 114.83 / 114.93 | 0.05 / 0.05 | win | 0.05 / 0.05 | win | 2 / 2 |
| search: no match, 32 bytes | vela | C libc | 5.13 / 5.12 | 83.50 / 83.45 | 0.06 / 0.06 | win | 0.07 / 0.07 | win | 2 / 3 |
| search: no match, 64 bytes | vela | C libc | 5.15 / 5.14 | 83.44 / 83.45 | 0.06 / 0.06 | win | 0.07 / 0.07 | win | 2 / 3 |
| search: every line, 7 bytes | vela | C libc | 7.64 / 7.63 | 13.25 / 13.35 | 0.58 / 0.57 | win | 0.60 / 0.59 | win | 2 / 3 |
| search: every line, 1 byte | vela | C libc | 7.64 / 7.68 | 6.80 / 6.88 | 1.12 / 1.12 | loss | 1.11 / 1.11 | loss | 2 / 3 |
| search: one line in six | vela | C libc | 6.06 / 6.18 | 40.13 / 40.25 | 0.15 / 0.15 | win | 0.16 / 0.17 | win | 2 / 3 |
| search: blocks of 64 | vela | C libc | 8.42 / 8.48 | 35.44 / 35.49 | 0.24 / 0.24 | win | 0.25 / 0.25 | win | 2 / 3 |
| search: blocks of 256 | vela | C libc | 6.83 / 6.87 | 54.41 / 54.49 | 0.13 / 0.13 | win | 0.14 / 0.14 | win | 2 / 3 |
| search: blocks of 4096 | vela | C libc | 5.34 / 5.35 | 80.90 / 80.99 | 0.07 / 0.07 | win | 0.07 / 0.07 | win | 2 / 3 |
| search: runs, 32 bytes | vela | C libc | 2.28 / 2.23 | 62.09 / 62.07 | 0.04 / 0.04 | win | 0.05 / 0.04 | win | 2 / 3 |
| search: runs, 101 bytes | vela | C libc | 4.23 / 4.27 | 78.78 / 79.00 | 0.05 / 0.05 | win | 0.06 / 0.06 | win | 2 / 3 |
| search: almost runs, 201 bytes | vela | C libc | 3.19 / 3.18 | 42.84 / 42.23 | 0.07 / 0.08 | win | 0.09 / 0.09 | win | 2 / 3 |
| search: equal blocks of 20 | vela | C libc | 13.07 / 13.06 | 3.17 / 3.19 | 4.12 / 4.10 | loss | 3.71 / 3.71 | loss | 2 / 3 |
| search: equal blocks of 4000 | vela | C libc | 3.53 / 3.50 | 4.03 / 3.99 | 0.88 / 0.88 | win | 0.90 / 0.91 | win | 2 / 3 |
| search: contains, no match | vela | C libc | 6.89 / 6.83 | 114.74 / 114.94 | 0.06 / 0.06 | win | 0.07 / 0.07 | win | 2 / 3 |

## Directory traversal and source search

### Native programs, walk

| Case | Vela | Rival | Vela CPU ms | Rival CPU ms | CPU ratio | CPU verdict | Wall ratio | Wall verdict | Load |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | --- | ---: |
| walk compiler | vela_files | rust_readdir | 4.75 / 4.76 | 4.29 / 4.30 | 1.11 / 1.11 | loss | 1.10 / 1.10 | loss | 2 / 3 |
| walk compiler | vela_files | bgrep_files | 4.75 / 4.76 | 4.41 / 4.40 | 1.08 / 1.08 | loss | 1.08 / 1.07 | loss | 2 / 3 |
| walk compiler | vela_walk | rust_readdir | 4.78 / 4.83 | 4.29 / 4.30 | 1.11 / 1.12 | loss | 1.11 / 1.12 | loss | 2 / 3 |
| walk compiler | vela_walk | bgrep_files | 4.78 / 4.83 | 4.41 / 4.40 | 1.08 / 1.10 | loss | 1.08 / 1.09 | loss | 2 / 3 |
| search compiler | vela | rust_memchr | 40.03 / 39.83 | 40.28 / 40.19 | 0.99 / 0.99 | tie | 0.99 / 0.99 | tie | 2 / 3 |
| search compiler | vela | rust_repository | 40.03 / 39.83 | 96.31 / 95.49 | 0.42 / 0.42 | win | 0.42 / 0.42 | win | 2 / 3 |
| search compiler | vela | blood_bgrep_1 | 40.03 / 39.83 | 40.29 / 40.52 | 0.99 / 0.98 | tie | 0.99 / 0.98 | tie | 2 / 3 |
| absent compiler | vela | rust_memchr | 36.57 / 36.49 | 36.51 / 36.64 | 1.00 / 1.00 | tie | 1.01 / 1.00 | tie | 2 / 3 |
| absent compiler | vela | blood_bgrep_1 | 36.57 / 36.49 | 37.10 / 36.88 | 0.99 / 0.99 | tie | 0.99 / 0.99 | tie | 2 / 3 |
| walk folder | vela_files | rust_readdir | 6.71 / 6.69 | 5.87 / 5.96 | 1.14 / 1.12 | loss | 1.14 / 1.12 | loss | 2 / 3 |
| walk folder | vela_files | bgrep_files | 6.71 / 6.69 | 5.73 / 5.75 | 1.17 / 1.16 | loss | 1.16 / 1.16 | loss | 2 / 3 |
| walk folder | vela_walk | rust_readdir | 6.79 / 6.77 | 5.87 / 5.96 | 1.16 / 1.14 | loss | 1.15 / 1.13 | loss | 2 / 3 |
| walk folder | vela_walk | bgrep_files | 6.79 / 6.77 | 5.73 / 5.75 | 1.18 / 1.18 | loss | 1.17 / 1.16 | loss | 2 / 3 |
| count folder | vela | rust_memchr | 128.9 / 128.4 | 129.4 / 129.8 | 1.00 / 0.99 | tie | 1.00 / 0.99 | tie | 2 / 3 |
| count folder | vela | rust_repository | 128.9 / 128.4 | 142.3 / 141.8 | 0.91 / 0.91 | win | 0.91 / 0.90 | win | 2 / 3 |
| count folder | vela | blood_bgrep_1 | 128.9 / 128.4 | 129.7 / 131.2 | 0.99 / 0.98 | tie | 1.00 / 0.98 | tie | 2 / 3 |

### Whole tools, walk

| Case | Vela | Rival | Vela CPU ms | Rival CPU ms | CPU ratio | CPU verdict | Wall ratio | Wall verdict | Load |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | --- | ---: |
| walk compiler | vela_files | ripgrep_1 | 4.75 / 4.76 | 5.29 / 5.33 | 0.90 / 0.89 | win | 0.91 / 0.89 | win | 2 / 3 |
| walk compiler | vela_files | bsd_find | 4.75 / 4.76 | 9.03 / 9.29 | 0.53 / 0.51 | win | 0.56 / 0.54 | win | 2 / 3 |
| walk compiler | vela_walk | ripgrep_1 | 4.78 / 4.83 | 5.29 / 5.33 | 0.90 / 0.91 | win | 0.91 / 0.91 | win | 2 / 3 |
| walk compiler | vela_walk | bsd_find | 4.78 / 4.83 | 9.03 / 9.29 | 0.53 / 0.52 | win | 0.56 / 0.55 | win | 2 / 3 |
| search compiler | vela | ripgrep_1 | 40.03 / 39.83 | 46.63 / 46.54 | 0.86 / 0.86 | win | 0.86 / 0.85 | win | 2 / 3 |
| search compiler | vela | ripgrep | 40.03 / 39.83 | 198.97 / 197.99 | 0.20 / 0.20 | win | 1.45 / 1.43 | loss | 2 / 3 |
| search compiler | vela | bsd_grep | 40.03 / 39.83 | 455.96 / 455.65 | 0.09 / 0.09 | win | 0.09 / 0.09 | win | 2 / 3 |
| absent compiler | vela | ripgrep_1 | 36.57 / 36.49 | 42.36 / 42.37 | 0.86 / 0.86 | win | 0.87 / 0.86 | win | 2 / 3 |
| absent compiler | vela | ripgrep | 36.57 / 36.49 | 284.93 / 282.21 | 0.13 / 0.13 | win | 1.17 / 1.19 | loss | 2 / 3 |
| absent compiler | vela | bsd_grep | 36.57 / 36.49 | 176.63 / 176.43 | 0.21 / 0.21 | win | 0.21 / 0.21 | win | 2 / 3 |
| walk folder | vela_files | ripgrep_1 | 6.71 / 6.69 | 7.80 / 7.91 | 0.86 / 0.85 | win | 0.87 / 0.86 | win | 2 / 3 |
| walk folder | vela_files | bsd_find | 6.71 / 6.69 | 19.48 / 18.98 | 0.34 / 0.35 | win | 0.36 / 0.37 | win | 2 / 3 |
| walk folder | vela_walk | ripgrep_1 | 6.79 / 6.77 | 7.80 / 7.91 | 0.87 / 0.86 | win | 0.87 / 0.86 | win | 2 / 3 |
| walk folder | vela_walk | bsd_find | 6.79 / 6.77 | 19.48 / 18.98 | 0.35 / 0.36 | win | 0.37 / 0.38 | win | 2 / 3 |
| count folder | vela | ripgrep_1 | 128.9 / 128.4 | 144.8 / 144.6 | 0.89 / 0.89 | win | 0.89 / 0.89 | win | 2 / 3 |
| count folder | vela | ripgrep | 128.9 / 128.4 | 2145.7 / 2131.0 | 0.06 / 0.06 | win | 0.66 / 0.66 | win | 2 / 3 |
| count folder | vela | bsd_grep | 128.9 / 128.4 | 160.7 / 156.9 | 0.80 / 0.82 | win | 0.80 / 0.82 | win | 2 / 3 |

## Regular expressions over a log

### Native programs, regex

| Case | Vela | Rival | Vela CPU ms | Rival CPU ms | CPU ratio | CPU verdict | Wall ratio | Wall verdict | Load |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | --- | ---: |
| regex homepage | vela | rust | 11.39 / 11.34 | 31.99 / 31.98 | 0.36 / 0.35 | win | 0.37 / 0.37 | win | 3 / 2 |
| regex homepage | vela | blood | 11.39 / 11.34 | 14.21 / 14.20 | 0.80 / 0.80 | win | 0.81 / 0.81 | win | 3 / 2 |
| regex matches homepage | vela | rust | 15.86 / 15.86 | 36.93 / 36.91 | 0.43 / 0.43 | win | 0.44 / 0.44 | win | 3 / 3 |
| regex matches homepage | vela | blood | 15.86 / 15.86 | 55.64 / 55.70 | 0.29 / 0.28 | win | 0.29 / 0.29 | win | 3 / 3 |
| regex count homepage | vela | rust | 11.36 / 11.43 | 34.99 / 35.06 | 0.32 / 0.33 | win | 0.34 / 0.34 | win | 3 / 3 |
| regex count homepage | vela | blood | 11.36 / 11.43 | 56.27 / 56.28 | 0.20 / 0.20 | win | 0.21 / 0.21 | win | 3 / 3 |
| regex rare literal | vela | rust | 4.59 / 4.55 | 4.82 / 4.87 | 0.95 / 0.93 | win | 0.97 / 0.95 | undecided | 3 / 3 |
| regex rare literal | vela | blood | 4.59 / 4.55 | 4.58 / 4.52 | 1.00 / 1.01 | tie | 1.01 / 1.01 | tie | 3 / 3 |
| regex matches rare literal | vela | rust | 4.43 / 4.44 | 4.69 / 4.72 | 0.95 / 0.94 | win | 0.96 / 0.95 | win | 3 / 3 |
| regex matches rare literal | vela | blood | 4.43 / 4.44 | 4.41 / 4.42 | 1.00 / 1.00 | tie | 1.01 / 1.01 | tie | 3 / 3 |
| regex count rare literal | vela | rust | 4.42 / 4.43 | 4.66 / 4.64 | 0.95 / 0.95 | win | 0.96 / 0.97 | undecided | 3 / 3 |
| regex count rare literal | vela | blood | 4.42 / 4.43 | 4.73 / 4.71 | 0.93 / 0.94 | win | 0.95 / 0.95 | win | 3 / 3 |
| regex rare alternation | vela | rust | 6.31 / 6.35 | 8.11 / 8.14 | 0.78 / 0.78 | win | 0.80 / 0.80 | win | 3 / 3 |
| regex rare alternation | vela | blood | 6.31 / 6.35 | 7.26 / 7.34 | 0.87 / 0.86 | win | 0.88 / 0.87 | win | 3 / 3 |
| regex matches rare alternation | vela | rust | 5.68 / 5.71 | 7.98 / 8.01 | 0.71 / 0.71 | win | 0.73 / 0.74 | win | 3 / 3 |
| regex matches rare alternation | vela | blood | 5.68 / 5.71 | 7.19 / 7.21 | 0.79 / 0.79 | win | 0.81 / 0.81 | win | 3 / 3 |
| regex count rare alternation | vela | rust | 5.63 / 5.66 | 7.97 / 8.01 | 0.71 / 0.71 | win | 0.73 / 0.73 | win | 2 / 3 |
| regex count rare alternation | vela | blood | 5.63 / 5.66 | 7.50 / 7.54 | 0.75 / 0.75 | win | 0.77 / 0.77 | win | 2 / 3 |
| regex common alternation | vela | rust | 10.02 / 10.02 | 10.56 / 10.60 | 0.95 / 0.95 | win | 0.95 / 0.95 | win | 2 / 3 |
| regex common alternation | vela | blood | 10.02 / 10.02 | 10.58 / 10.58 | 0.95 / 0.95 | win | 0.95 / 0.95 | win | 2 / 3 |
| regex matches common alternation | vela | rust | 9.85 / 10.02 | 9.66 / 9.68 | 1.02 / 1.03 | undecided | 1.01 / 1.01 | tie | 2 / 3 |
| regex matches common alternation | vela | blood | 9.85 / 10.02 | 9.13 / 9.16 | 1.08 / 1.09 | loss | 1.06 / 1.06 | loss | 2 / 3 |
| regex count common alternation | vela | rust | 8.12 / 8.22 | 9.49 / 9.54 | 0.86 / 0.86 | win | 0.87 / 0.87 | win | 2 / 3 |
| regex count common alternation | vela | blood | 8.12 / 8.22 | 10.73 / 10.78 | 0.76 / 0.76 | win | 0.77 / 0.78 | win | 2 / 3 |
| regex classes without a literal | vela | rust | 11.01 / 11.05 | 88.94 / 88.88 | 0.12 / 0.12 | win | 0.13 / 0.13 | win | 3 / 3 |
| regex classes without a literal | vela | blood | 11.01 / 11.05 | 50.03 / 50.03 | 0.22 / 0.22 | win | 0.23 / 0.23 | win | 3 / 3 |
| regex matches classes without a literal | vela | rust | 10.59 / 10.56 | 90.34 / 90.35 | 0.12 / 0.12 | win | 0.12 / 0.12 | win | 3 / 2 |
| regex matches classes without a literal | vela | blood | 10.59 / 10.56 | 51.45 / 51.44 | 0.21 / 0.21 | win | 0.22 / 0.22 | win | 3 / 2 |
| regex count classes without a literal | vela | rust | 10.62 / 10.52 | 90.20 / 90.17 | 0.12 / 0.12 | win | 0.12 / 0.12 | win | 3 / 2 |
| regex count classes without a literal | vela | blood | 10.62 / 10.52 | 51.95 / 51.91 | 0.20 / 0.20 | win | 0.21 / 0.21 | win | 3 / 2 |
| regex anchored | vela | rust | 8.22 / 8.19 | 18.94 / 18.93 | 0.43 / 0.43 | win | 0.45 / 0.45 | win | 2 / 2 |
| regex anchored | vela | blood | 8.22 / 8.19 | 28.59 / 28.52 | 0.29 / 0.29 | win | 0.30 / 0.30 | win | 2 / 2 |
| regex matches anchored | vela | rust | 12.26 / 12.27 | 17.05 / 17.08 | 0.72 / 0.72 | win | 0.73 / 0.73 | win | 2 / 2 |
| regex matches anchored | vela | blood | 12.26 / 12.27 | 42.18 / 42.15 | 0.29 / 0.29 | win | 0.30 / 0.30 | win | 2 / 2 |
| regex count anchored | vela | rust | 8.96 / 8.91 | 16.16 / 16.14 | 0.55 / 0.55 | win | 0.57 / 0.57 | win | 2 / 2 |
| regex count anchored | vela | blood | 8.96 / 8.91 | 40.93 / 40.96 | 0.22 / 0.22 | win | 0.23 / 0.23 | win | 2 / 2 |
| regex every byte | vela | rust | 10.55 / 10.58 | 91.75 / 91.87 | 0.11 / 0.12 | win | 0.12 / 0.12 | win | 2 / 2 |
| regex every byte | vela | blood | 10.55 / 10.58 | 53.15 / 53.13 | 0.20 / 0.20 | win | 0.21 / 0.21 | win | 2 / 2 |
| regex matches every byte | vela | rust | 14.02 / 14.04 | 92.95 / 93.47 | 0.15 / 0.15 | win | 0.16 / 0.16 | win | 2 / 3 |
| regex matches every byte | vela | blood | 14.02 / 14.04 | 55.75 / 55.81 | 0.25 / 0.25 | win | 0.26 / 0.26 | win | 2 / 3 |
| regex count every byte | vela | rust | 10.39 / 10.39 | 93.33 / 93.41 | 0.11 / 0.11 | win | 0.12 / 0.12 | win | 3 / 3 |
| regex count every byte | vela | blood | 10.39 / 10.39 | 55.72 / 55.77 | 0.19 / 0.19 | win | 0.20 / 0.20 | win | 3 / 3 |

### Whole tools, regex

| Case | Vela | Rival | Vela CPU ms | Rival CPU ms | CPU ratio | CPU verdict | Wall ratio | Wall verdict | Load |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | --- | ---: |
| regex homepage | vela | ripgrep | 11.39 / 11.34 | 31.69 / 31.71 | 0.36 / 0.36 | win | 0.37 / 0.37 | win | 3 / 2 |
| regex homepage | vela | BSD grep | 11.39 / 11.34 | 456.03 / 456.67 | 0.02 / 0.02 | win | 0.03 / 0.03 | win | 3 / 2 |
| regex matches homepage | vela | ripgrep | 15.86 / 15.86 | 35.34 / 35.36 | 0.45 / 0.45 | win | 0.46 / 0.46 | win | 3 / 3 |
| regex count homepage | vela | ripgrep | 11.36 / 11.43 | 33.81 / 33.81 | 0.34 / 0.34 | win | 0.35 / 0.35 | win | 3 / 3 |
| regex rare literal | vela | ripgrep | 4.59 / 4.55 | 6.13 / 6.11 | 0.75 / 0.74 | win | 0.77 / 0.76 | win | 3 / 3 |
| regex rare literal | vela | BSD grep | 4.59 / 4.55 | 228.78 / 229.41 | 0.02 / 0.02 | win | 0.02 / 0.02 | win | 3 / 3 |
| regex matches rare literal | vela | ripgrep | 4.43 / 4.44 | 5.98 / 6.03 | 0.74 / 0.74 | win | 0.76 / 0.75 | win | 3 / 3 |
| regex count rare literal | vela | ripgrep | 4.42 / 4.43 | 5.94 / 6.02 | 0.74 / 0.74 | win | 0.76 / 0.76 | win | 3 / 3 |
| regex rare alternation | vela | ripgrep | 6.31 / 6.35 | 9.39 / 9.43 | 0.67 / 0.67 | win | 0.69 / 0.69 | win | 3 / 3 |
| regex rare alternation | vela | BSD grep | 6.31 / 6.35 | 896.65 / 899.67 | 0.01 / 0.01 | win | 0.01 / 0.01 | win | 3 / 3 |
| regex matches rare alternation | vela | ripgrep | 5.68 / 5.71 | 9.26 / 9.30 | 0.61 / 0.61 | win | 0.63 / 0.63 | win | 3 / 3 |
| regex count rare alternation | vela | ripgrep | 5.63 / 5.66 | 9.20 / 9.23 | 0.61 / 0.61 | win | 0.63 / 0.63 | win | 2 / 3 |
| regex common alternation | vela | ripgrep | 10.02 / 10.02 | 14.27 / 14.26 | 0.70 / 0.70 | win | 0.71 / 0.71 | win | 2 / 3 |
| regex common alternation | vela | BSD grep | 10.02 / 10.02 | 662.97 / 662.46 | 0.02 / 0.02 | win | 0.02 / 0.02 | win | 2 / 3 |
| regex matches common alternation | vela | ripgrep | 9.85 / 10.02 | 13.88 / 13.93 | 0.71 / 0.72 | win | 0.71 / 0.71 | win | 2 / 3 |
| regex count common alternation | vela | ripgrep | 8.12 / 8.22 | 13.02 / 13.12 | 0.62 / 0.63 | win | 0.64 / 0.64 | win | 2 / 3 |
| regex classes without a literal | vela | ripgrep | 11.01 / 11.05 | 122.46 / 122.56 | 0.09 / 0.09 | win | 0.09 / 0.10 | win | 3 / 3 |
| regex classes without a literal | vela | BSD grep | 11.01 / 11.05 | 1567.73 / 1596.64 | 0.01 / 0.01 | win | 0.01 / 0.01 | win | 3 / 3 |
| regex matches classes without a literal | vela | ripgrep | 10.59 / 10.56 | 123.13 / 122.54 | 0.09 / 0.09 | win | 0.09 / 0.09 | win | 3 / 2 |
| regex count classes without a literal | vela | ripgrep | 10.62 / 10.52 | 123.03 / 122.51 | 0.09 / 0.09 | win | 0.09 / 0.09 | win | 3 / 2 |
| regex anchored | vela | ripgrep | 8.22 / 8.19 | 10.62 / 10.59 | 0.77 / 0.77 | win | 0.79 / 0.78 | win | 2 / 2 |
| regex anchored | vela | BSD grep | 8.22 / 8.19 | 270.75 / 270.07 | 0.03 / 0.03 | win | 0.03 / 0.03 | win | 2 / 2 |
| regex matches anchored | vela | ripgrep | 12.26 / 12.27 | 11.20 / 11.28 | 1.09 / 1.09 | loss | 1.09 / 1.08 | loss | 2 / 2 |
| regex count anchored | vela | ripgrep | 8.96 / 8.91 | 10.60 / 10.60 | 0.85 / 0.84 | win | 0.85 / 0.85 | win | 2 / 2 |
| regex every byte | vela | ripgrep | 10.55 / 10.58 | 86.87 / 87.11 | 0.12 / 0.12 | win | 0.13 / 0.13 | win | 2 / 2 |
| regex every byte | vela | BSD grep | 10.55 / 10.58 | 2544.68 / 2563.57 | 0.00 / 0.00 | win | 0.00 / 0.00 | win | 2 / 2 |
| regex matches every byte | vela | ripgrep | 14.02 / 14.04 | 87.65 / 87.50 | 0.16 / 0.16 | win | 0.17 / 0.17 | win | 2 / 3 |
| regex count every byte | vela | ripgrep | 10.39 / 10.39 | 88.44 / 87.85 | 0.12 / 0.12 | win | 0.12 / 0.12 | win | 3 / 3 |

## DEFLATE compression

### Native programs, deflate

| Case | Vela | Rival | Vela CPU ms | Rival CPU ms | CPU ratio | CPU verdict | Wall ratio | Wall verdict | Load |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | --- | ---: |
| compress-1-source-4m | vela | rust-miniz | 10.02 / 10.02 | 14.61 / 14.61 | 0.69 / 0.69 | win | 0.69 / 0.69 | win | 2 / 3 |
| compress-1-source-4m | vela | rust-zlibrs | 10.02 / 10.02 | 10.02 / 10.02 | 1.00 / 1.00 | tie | 0.99 / 0.99 | tie | 2 / 3 |
| compress-1-source-4m | vela | blood | 10.02 / 10.02 | 8.32 / 8.31 | 1.20 / 1.21 | loss | 1.18 / 1.18 | loss | 2 / 3 |
| compress-1-log-4m | vela | rust-miniz | 8.72 / 8.73 | 11.91 / 11.98 | 0.73 / 0.73 | win | 0.74 / 0.74 | win | 2 / 3 |
| compress-1-log-4m | vela | rust-zlibrs | 8.72 / 8.73 | 8.54 / 8.62 | 1.02 / 1.01 | tie | 1.02 / 1.02 | tie | 2 / 3 |
| compress-1-log-4m | vela | blood | 8.72 / 8.73 | 7.07 / 7.08 | 1.23 / 1.23 | loss | 1.22 / 1.22 | loss | 2 / 3 |
| compress-1-table-4m | vela | rust-miniz | 10.09 / 10.08 | 15.23 / 15.21 | 0.66 / 0.66 | win | 0.67 / 0.67 | win | 2 / 3 |
| compress-1-table-4m | vela | rust-zlibrs | 10.09 / 10.08 | 12.50 / 12.50 | 0.81 / 0.81 | win | 0.82 / 0.82 | win | 2 / 3 |
| compress-1-table-4m | vela | blood | 10.09 / 10.08 | 10.36 / 10.36 | 0.97 / 0.97 | tie | 0.98 / 0.98 | tie | 2 / 3 |
| compress-1-events-4m | vela | rust-miniz | 7.16 / 7.18 | 8.96 / 9.00 | 0.80 / 0.80 | win | 0.81 / 0.81 | win | 2 / 3 |
| compress-1-events-4m | vela | rust-zlibrs | 7.16 / 7.18 | 7.32 / 7.27 | 0.98 / 0.99 | tie | 0.99 / 0.99 | tie | 2 / 3 |
| compress-1-events-4m | vela | blood | 7.16 / 7.18 | 5.53 / 5.54 | 1.30 / 1.30 | loss | 1.28 / 1.28 | loss | 2 / 3 |
| compress-1-macho-4m | vela | rust-miniz | 15.28 / 15.29 | 20.37 / 20.34 | 0.75 / 0.75 | win | 0.76 / 0.76 | win | 3 / 3 |
| compress-1-macho-4m | vela | rust-zlibrs | 15.28 / 15.29 | 20.13 / 20.12 | 0.76 / 0.76 | win | 0.77 / 0.77 | win | 3 / 3 |
| compress-1-macho-4m | vela | blood | 15.28 / 15.29 | 13.12 / 13.10 | 1.16 / 1.17 | loss | 1.16 / 1.16 | loss | 3 / 3 |
| compress-1-random-4m | vela | rust-miniz | 3.73 / 3.70 | 11.97 / 11.95 | 0.31 / 0.31 | win | 0.34 / 0.34 | win | 3 / 3 |
| compress-1-random-4m | vela | rust-zlibrs | 3.73 / 3.70 | 29.23 / 29.13 | 0.13 / 0.13 | win | 0.14 / 0.14 | win | 3 / 3 |
| compress-1-random-4m | vela | blood | 3.73 / 3.70 | 4.27 / 4.27 | 0.87 / 0.87 | win | 0.89 / 0.88 | win | 3 / 3 |
| compress-1-mixed-4m | vela | rust-miniz | 10.05 / 10.05 | 14.77 / 14.74 | 0.68 / 0.68 | win | 0.69 / 0.69 | win | 3 / 3 |
| compress-1-mixed-4m | vela | rust-zlibrs | 10.05 / 10.05 | 10.12 / 10.10 | 0.99 / 0.99 | tie | 0.99 / 1.00 | tie | 3 / 3 |
| compress-1-mixed-4m | vela | blood | 10.05 / 10.05 | 8.47 / 8.46 | 1.19 / 1.19 | loss | 1.18 / 1.18 | loss | 3 / 3 |
| compress-6-source-4m | vela | rust-miniz | 28.16 / 28.25 | 54.79 / 54.82 | 0.51 / 0.52 | win | 0.52 / 0.52 | win | 3 / 3 |
| compress-6-source-4m | vela | rust-zlibrs | 28.16 / 28.25 | 30.92 / 30.98 | 0.91 / 0.91 | win | 0.91 / 0.91 | win | 3 / 3 |
| compress-6-source-4m | vela | blood | 28.16 / 28.25 | 18.61 / 18.64 | 1.51 / 1.52 | loss | 1.50 / 1.50 | loss | 3 / 3 |
| compress-6-log-4m | vela | rust-miniz | 24.49 / 24.44 | 53.41 / 53.37 | 0.46 / 0.46 | win | 0.46 / 0.46 | win | 3 / 3 |
| compress-6-log-4m | vela | rust-zlibrs | 24.49 / 24.44 | 25.14 / 25.15 | 0.97 / 0.97 | tie | 0.97 / 0.97 | tie | 3 / 3 |
| compress-6-log-4m | vela | blood | 24.49 / 24.44 | 17.16 / 17.17 | 1.43 / 1.42 | loss | 1.42 / 1.41 | loss | 3 / 3 |
| compress-6-table-4m | vela | rust-miniz | 23.57 / 23.58 | 80.02 / 80.02 | 0.29 / 0.29 | win | 0.30 / 0.30 | win | 3 / 4 |
| compress-6-table-4m | vela | rust-zlibrs | 23.57 / 23.58 | 48.57 / 48.60 | 0.49 / 0.49 | win | 0.49 / 0.49 | win | 3 / 4 |
| compress-6-table-4m | vela | blood | 23.57 / 23.58 | 26.42 / 26.39 | 0.89 / 0.89 | win | 0.90 / 0.90 | win | 3 / 4 |
| compress-6-events-4m | vela | rust-miniz | 24.35 / 24.42 | 33.75 / 33.73 | 0.72 / 0.72 | win | 0.73 / 0.73 | win | 3 / 4 |
| compress-6-events-4m | vela | rust-zlibrs | 24.35 / 24.42 | 21.35 / 21.31 | 1.14 / 1.15 | loss | 1.14 / 1.14 | loss | 3 / 4 |
| compress-6-events-4m | vela | blood | 24.35 / 24.42 | 15.01 / 15.02 | 1.62 / 1.63 | loss | 1.61 / 1.61 | loss | 3 / 4 |
| compress-6-macho-4m | vela | rust-miniz | 26.11 / 26.11 | 90.93 / 90.92 | 0.29 / 0.29 | win | 0.29 / 0.29 | win | 3 / 4 |
| compress-6-macho-4m | vela | rust-zlibrs | 26.11 / 26.11 | 45.65 / 45.65 | 0.57 / 0.57 | win | 0.58 / 0.58 | win | 3 / 4 |
| compress-6-macho-4m | vela | blood | 26.11 / 26.11 | 22.19 / 22.16 | 1.18 / 1.18 | loss | 1.17 / 1.17 | loss | 3 / 4 |
| compress-6-random-4m | vela | rust-miniz | 7.33 / 7.36 | 60.49 / 59.87 | 0.12 / 0.12 | win | 0.13 / 0.13 | win | 3 / 4 |
| compress-6-random-4m | vela | rust-zlibrs | 7.33 / 7.36 | 45.08 / 45.09 | 0.16 / 0.16 | win | 0.17 / 0.17 | win | 3 / 4 |
| compress-6-random-4m | vela | blood | 7.33 / 7.36 | 2.55 / 2.53 | 2.88 / 2.90 | loss | 2.56 / 2.58 | loss | 3 / 4 |
| compress-6-mixed-4m | vela | rust-miniz | 27.94 / 27.93 | 55.67 / 55.71 | 0.50 / 0.50 | win | 0.51 / 0.51 | win | 3 / 4 |
| compress-6-mixed-4m | vela | rust-zlibrs | 27.94 / 27.93 | 31.96 / 31.98 | 0.87 / 0.87 | win | 0.88 / 0.88 | win | 3 / 4 |
| compress-6-mixed-4m | vela | blood | 27.94 / 27.93 | 18.88 / 18.87 | 1.48 / 1.48 | loss | 1.47 / 1.47 | loss | 3 / 4 |
| compress-9-source-4m | vela | rust-miniz | 77.48 / 77.48 | 86.63 / 86.68 | 0.89 / 0.89 | win | 0.90 / 0.89 | win | 3 / 2 |
| compress-9-source-4m | vela | rust-zlibrs | 77.48 / 77.48 | 53.83 / 53.84 | 1.44 / 1.44 | loss | 1.44 / 1.44 | loss | 3 / 2 |
| compress-9-source-4m | vela | blood | 77.48 / 77.48 | 35.00 / 35.01 | 2.21 / 2.21 | loss | 2.20 / 2.20 | loss | 3 / 2 |
| compress-9-log-4m | vela | rust-miniz | 68.19 / 67.97 | 108.43 / 108.42 | 0.63 / 0.63 | win | 0.63 / 0.63 | win | 3 / 2 |
| compress-9-log-4m | vela | rust-zlibrs | 68.19 / 67.97 | 41.29 / 41.32 | 1.65 / 1.64 | loss | 1.64 / 1.64 | loss | 3 / 2 |
| compress-9-log-4m | vela | blood | 68.19 / 67.97 | 36.06 / 36.02 | 1.89 / 1.89 | loss | 1.88 / 1.87 | loss | 3 / 2 |
| compress-9-table-4m | vela | rust-miniz | 60.23 / 60.23 | 137.89 / 137.82 | 0.44 / 0.44 | win | 0.44 / 0.44 | win | 4 / 2 |
| compress-9-table-4m | vela | rust-zlibrs | 60.23 / 60.23 | 111.25 / 111.39 | 0.54 / 0.54 | win | 0.54 / 0.54 | win | 4 / 2 |
| compress-9-table-4m | vela | blood | 60.23 / 60.23 | 47.00 / 47.02 | 1.28 / 1.28 | loss | 1.28 / 1.28 | loss | 4 / 2 |
| compress-9-events-4m | vela | rust-miniz | 64.50 / 64.46 | 61.35 / 61.37 | 1.05 / 1.05 | loss | 1.05 / 1.05 | loss | 3 / 2 |
| compress-9-events-4m | vela | rust-zlibrs | 64.50 / 64.46 | 35.44 / 35.46 | 1.82 / 1.82 | loss | 1.81 / 1.81 | loss | 3 / 2 |
| compress-9-events-4m | vela | blood | 64.50 / 64.46 | 34.05 / 34.04 | 1.89 / 1.89 | loss | 1.88 / 1.88 | loss | 3 / 2 |
| compress-9-macho-4m | vela | rust-miniz | 59.05 / 59.00 | 95.95 / 95.98 | 0.62 / 0.61 | win | 0.62 / 0.62 | win | 3 / 2 |
| compress-9-macho-4m | vela | rust-zlibrs | 59.05 / 59.00 | 84.76 / 84.75 | 0.70 / 0.70 | win | 0.70 / 0.70 | win | 3 / 2 |
| compress-9-macho-4m | vela | blood | 59.05 / 59.00 | 45.19 / 45.18 | 1.31 / 1.31 | loss | 1.30 / 1.30 | loss | 3 / 2 |
| compress-9-random-4m | vela | rust-miniz | 12.62 / 12.53 | 60.45 / 60.22 | 0.21 / 0.21 | win | 0.22 / 0.22 | win | 3 / 2 |
| compress-9-random-4m | vela | rust-zlibrs | 12.62 / 12.53 | 53.52 / 53.53 | 0.24 / 0.23 | win | 0.24 / 0.24 | win | 3 / 2 |
| compress-9-random-4m | vela | blood | 12.62 / 12.53 | 2.65 / 2.65 | 4.76 / 4.73 | loss | 4.10 / 4.06 | loss | 3 / 2 |
| compress-9-mixed-4m | vela | rust-miniz | 76.24 / 76.40 | 86.88 / 86.95 | 0.88 / 0.88 | win | 0.88 / 0.88 | win | 3 / 2 |
| compress-9-mixed-4m | vela | rust-zlibrs | 76.24 / 76.40 | 54.52 / 54.54 | 1.40 / 1.40 | loss | 1.39 / 1.40 | loss | 3 / 2 |
| compress-9-mixed-4m | vela | blood | 76.24 / 76.40 | 35.69 / 35.71 | 2.14 / 2.14 | loss | 2.12 / 2.12 | loss | 3 / 2 |
| compress-short-1-200 | vela | rust-miniz | 60.80 / 60.64 | 43.23 / 43.23 | 1.41 / 1.40 | loss | 1.40 / 1.40 | loss | 3 / 2 |
| compress-short-1-200 | vela | rust-zlibrs | 60.80 / 60.64 | 35.48 / 35.79 | 1.71 / 1.69 | loss | 1.71 / 1.69 | loss | 3 / 2 |
| compress-short-1-200 | vela | blood | 60.80 / 60.64 | 40.95 / 40.95 | 1.48 / 1.48 | loss | 1.48 / 1.48 | loss | 3 / 2 |
| compress-short-1-1000 | vela | rust-miniz | 16.35 / 16.36 | 14.52 / 14.54 | 1.13 / 1.13 | loss | 1.12 / 1.12 | loss | 3 / 2 |
| compress-short-1-1000 | vela | rust-zlibrs | 16.35 / 16.36 | 10.60 / 10.60 | 1.54 / 1.54 | loss | 1.52 / 1.52 | loss | 3 / 2 |
| compress-short-1-1000 | vela | blood | 16.35 / 16.36 | 17.84 / 17.84 | 0.92 / 0.92 | win | 0.92 / 0.92 | win | 3 / 2 |
| compress-short-1-4096 | vela | rust-miniz | 9.02 / 9.03 | 8.95 / 8.95 | 1.01 / 1.01 | tie | 1.01 / 1.01 | tie | 3 / 2 |
| compress-short-1-4096 | vela | rust-zlibrs | 9.02 / 9.03 | 6.26 / 6.29 | 1.44 / 1.44 | loss | 1.42 / 1.42 | loss | 3 / 2 |
| compress-short-1-4096 | vela | blood | 9.02 / 9.03 | 5.69 / 5.68 | 1.59 / 1.59 | loss | 1.55 / 1.56 | loss | 3 / 2 |
| compress-short-6-200 | vela | rust-miniz | 81.96 / 81.90 | 55.64 / 55.75 | 1.47 / 1.47 | loss | 1.47 / 1.47 | loss | 3 / 2 |
| compress-short-6-200 | vela | rust-zlibrs | 81.96 / 81.90 | 74.89 / 74.97 | 1.09 / 1.09 | loss | 1.09 / 1.09 | loss | 3 / 2 |
| compress-short-6-200 | vela | blood | 81.96 / 81.90 | 40.94 / 40.94 | 2.00 / 2.00 | loss | 1.99 / 1.99 | loss | 3 / 2 |
| compress-short-6-1000 | vela | rust-miniz | 31.05 / 31.02 | 22.54 / 22.56 | 1.38 / 1.38 | loss | 1.37 / 1.37 | loss | 3 / 2 |
| compress-short-6-1000 | vela | rust-zlibrs | 31.05 / 31.02 | 24.69 / 24.75 | 1.26 / 1.25 | loss | 1.25 / 1.25 | loss | 3 / 2 |
| compress-short-6-1000 | vela | blood | 31.05 / 31.02 | 17.86 / 17.86 | 1.74 / 1.74 | loss | 1.72 / 1.72 | loss | 3 / 2 |
| compress-short-6-4096 | vela | rust-miniz | 22.81 / 22.80 | 19.37 / 19.38 | 1.18 / 1.18 | loss | 1.17 / 1.18 | loss | 3 / 3 |
| compress-short-6-4096 | vela | rust-zlibrs | 22.81 / 22.80 | 14.93 / 14.94 | 1.53 / 1.53 | loss | 1.51 / 1.51 | loss | 3 / 3 |
| compress-short-6-4096 | vela | blood | 22.81 / 22.80 | 12.26 / 12.27 | 1.86 / 1.86 | loss | 1.83 / 1.83 | loss | 3 / 3 |
| compress-short-9-200 | vela | rust-miniz | 124.32 / 124.33 | 55.60 / 55.74 | 2.24 / 2.23 | loss | 2.23 / 2.22 | loss | 3 / 3 |
| compress-short-9-200 | vela | rust-zlibrs | 124.32 / 124.33 | 66.53 / 66.58 | 1.87 / 1.87 | loss | 1.86 / 1.86 | loss | 3 / 3 |
| compress-short-9-200 | vela | blood | 124.32 / 124.33 | 40.97 / 40.93 | 3.03 / 3.04 | loss | 3.01 / 3.01 | loss | 3 / 3 |
| compress-short-9-1000 | vela | rust-miniz | 50.73 / 50.75 | 22.62 / 22.64 | 2.24 / 2.24 | loss | 2.22 / 2.22 | loss | 3 / 3 |
| compress-short-9-1000 | vela | rust-zlibrs | 50.73 / 50.75 | 25.97 / 25.89 | 1.95 / 1.96 | loss | 1.94 / 1.95 | loss | 3 / 3 |
| compress-short-9-1000 | vela | blood | 50.73 / 50.75 | 17.86 / 17.88 | 2.84 / 2.84 | loss | 2.79 / 2.80 | loss | 3 / 3 |
| compress-short-9-4096 | vela | rust-miniz | 39.32 / 39.30 | 20.01 / 20.01 | 1.96 / 1.96 | loss | 1.96 / 1.96 | loss | 3 / 2 |
| compress-short-9-4096 | vela | rust-zlibrs | 39.32 / 39.30 | 18.62 / 18.64 | 2.11 / 2.11 | loss | 2.08 / 2.08 | loss | 3 / 2 |
| compress-short-9-4096 | vela | blood | 39.32 / 39.30 | 20.93 / 20.94 | 1.88 / 1.88 | loss | 1.86 / 1.86 | loss | 3 / 2 |

### Libraries in another language, deflate

| Case | Vela | Rival | Vela CPU ms | Rival CPU ms | CPU ratio | CPU verdict | Wall ratio | Wall verdict | Load |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | --- | ---: |
| compress-1-source-4m | vela | libdeflate | 10.02 / 10.02 | 10.72 / 10.72 | 0.93 / 0.93 | win | 0.93 / 0.92 | win | 2 / 3 |
| compress-1-source-4m | vela | apple-zlib | 10.02 / 10.02 | 20.18 / 20.22 | 0.50 / 0.50 | win | 0.50 / 0.50 | win | 2 / 3 |
| compress-1-log-4m | vela | libdeflate | 8.72 / 8.73 | 8.24 / 8.24 | 1.06 / 1.06 | loss | 1.06 / 1.06 | loss | 2 / 3 |
| compress-1-log-4m | vela | apple-zlib | 8.72 / 8.73 | 15.97 / 16.03 | 0.55 / 0.54 | win | 0.56 / 0.56 | win | 2 / 3 |
| compress-1-table-4m | vela | libdeflate | 10.09 / 10.08 | 11.60 / 11.60 | 0.87 / 0.87 | win | 0.88 / 0.88 | win | 2 / 3 |
| compress-1-table-4m | vela | apple-zlib | 10.09 / 10.08 | 20.19 / 20.19 | 0.50 / 0.50 | win | 0.51 / 0.51 | win | 2 / 3 |
| compress-1-events-4m | vela | libdeflate | 7.16 / 7.18 | 7.08 / 7.10 | 1.01 / 1.01 | tie | 1.02 / 1.02 | tie | 2 / 3 |
| compress-1-events-4m | vela | apple-zlib | 7.16 / 7.18 | 11.79 / 11.83 | 0.61 / 0.61 | win | 0.63 / 0.62 | win | 2 / 3 |
| compress-1-macho-4m | vela | libdeflate | 15.28 / 15.29 | 22.85 / 22.88 | 0.67 / 0.67 | win | 0.68 / 0.68 | win | 3 / 3 |
| compress-1-macho-4m | vela | apple-zlib | 15.28 / 15.29 | 50.02 / 50.02 | 0.31 / 0.31 | win | 0.31 / 0.31 | win | 3 / 3 |
| compress-1-random-4m | vela | libdeflate | 3.73 / 3.70 | 23.56 / 23.51 | 0.16 / 0.16 | win | 0.18 / 0.18 | win | 3 / 3 |
| compress-1-random-4m | vela | apple-zlib | 3.73 / 3.70 | 56.90 / 56.89 | 0.07 / 0.07 | win | 0.07 / 0.07 | win | 3 / 3 |
| compress-1-mixed-4m | vela | libdeflate | 10.05 / 10.05 | 10.89 / 10.89 | 0.92 / 0.92 | win | 0.93 / 0.93 | win | 3 / 3 |
| compress-1-mixed-4m | vela | apple-zlib | 10.05 / 10.05 | 20.38 / 20.37 | 0.49 / 0.49 | win | 0.51 / 0.51 | win | 3 / 3 |
| compress-6-source-4m | vela | libdeflate | 28.16 / 28.25 | 22.45 / 22.50 | 1.25 / 1.26 | loss | 1.25 / 1.25 | loss | 3 / 3 |
| compress-6-source-4m | vela | apple-zlib | 28.16 / 28.25 | 60.25 / 60.30 | 0.47 / 0.47 | win | 0.47 / 0.47 | win | 3 / 3 |
| compress-6-log-4m | vela | libdeflate | 24.49 / 24.44 | 21.65 / 21.69 | 1.13 / 1.13 | loss | 1.13 / 1.12 | loss | 3 / 3 |
| compress-6-log-4m | vela | apple-zlib | 24.49 / 24.44 | 42.26 / 42.25 | 0.58 / 0.58 | win | 0.58 / 0.58 | win | 3 / 3 |
| compress-6-table-4m | vela | libdeflate | 23.57 / 23.58 | 31.39 / 31.35 | 0.75 / 0.75 | win | 0.76 / 0.76 | win | 3 / 4 |
| compress-6-table-4m | vela | apple-zlib | 23.57 / 23.58 | 86.52 / 86.66 | 0.27 / 0.27 | win | 0.28 / 0.28 | win | 3 / 4 |
| compress-6-events-4m | vela | libdeflate | 24.35 / 24.42 | 16.79 / 16.80 | 1.45 / 1.45 | loss | 1.44 / 1.44 | loss | 3 / 4 |
| compress-6-events-4m | vela | apple-zlib | 24.35 / 24.42 | 28.94 / 28.96 | 0.84 / 0.84 | win | 0.85 / 0.85 | win | 3 / 4 |
| compress-6-macho-4m | vela | libdeflate | 26.11 / 26.11 | 36.88 / 36.87 | 0.71 / 0.71 | win | 0.71 / 0.71 | win | 3 / 4 |
| compress-6-macho-4m | vela | apple-zlib | 26.11 / 26.11 | 118.07 / 118.05 | 0.22 / 0.22 | win | 0.22 / 0.23 | win | 3 / 4 |
| compress-6-random-4m | vela | libdeflate | 7.33 / 7.36 | 32.13 / 32.15 | 0.23 / 0.23 | win | 0.24 / 0.24 | win | 3 / 4 |
| compress-6-random-4m | vela | apple-zlib | 7.33 / 7.36 | 57.81 / 57.79 | 0.13 / 0.13 | win | 0.14 / 0.14 | win | 3 / 4 |
| compress-6-mixed-4m | vela | libdeflate | 27.94 / 27.93 | 23.20 / 23.17 | 1.20 / 1.21 | loss | 1.20 / 1.20 | loss | 3 / 4 |
| compress-6-mixed-4m | vela | apple-zlib | 27.94 / 27.93 | 61.58 / 61.62 | 0.45 / 0.45 | win | 0.46 / 0.46 | win | 3 / 4 |
| compress-9-source-4m | vela | libdeflate | 77.48 / 77.48 | 50.34 / 50.35 | 1.54 / 1.54 | loss | 1.53 / 1.53 | loss | 3 / 2 |
| compress-9-source-4m | vela | apple-zlib | 77.48 / 77.48 | 150.26 / 150.28 | 0.52 / 0.52 | win | 0.52 / 0.52 | win | 3 / 2 |
| compress-9-log-4m | vela | libdeflate | 68.19 / 67.97 | 100.59 / 100.62 | 0.68 / 0.68 | win | 0.68 / 0.68 | win | 3 / 2 |
| compress-9-log-4m | vela | apple-zlib | 68.19 / 67.97 | 136.41 / 136.35 | 0.50 / 0.50 | win | 0.50 / 0.50 | win | 3 / 2 |
| compress-9-table-4m | vela | libdeflate | 60.23 / 60.23 | 119.05 / 119.02 | 0.51 / 0.51 | win | 0.51 / 0.51 | win | 4 / 2 |
| compress-9-table-4m | vela | apple-zlib | 60.23 / 60.23 | 214.03 / 214.03 | 0.28 / 0.28 | win | 0.28 / 0.28 | win | 4 / 2 |
| compress-9-events-4m | vela | libdeflate | 64.50 / 64.46 | 77.78 / 77.83 | 0.83 / 0.83 | win | 0.83 / 0.83 | win | 3 / 2 |
| compress-9-events-4m | vela | apple-zlib | 64.50 / 64.46 | 87.28 / 87.29 | 0.74 / 0.74 | win | 0.74 / 0.74 | win | 3 / 2 |
| compress-9-macho-4m | vela | libdeflate | 59.05 / 59.00 | 42.71 / 42.69 | 1.38 / 1.38 | loss | 1.38 / 1.38 | loss | 3 / 2 |
| compress-9-macho-4m | vela | apple-zlib | 59.05 / 59.00 | 124.69 / 124.63 | 0.47 / 0.47 | win | 0.48 / 0.48 | win | 3 / 2 |
| compress-9-random-4m | vela | libdeflate | 12.62 / 12.53 | 31.95 / 31.94 | 0.39 / 0.39 | win | 0.41 / 0.40 | win | 3 / 2 |
| compress-9-random-4m | vela | apple-zlib | 12.62 / 12.53 | 57.79 / 57.72 | 0.22 / 0.22 | win | 0.23 / 0.22 | win | 3 / 2 |
| compress-9-mixed-4m | vela | libdeflate | 76.24 / 76.40 | 50.87 / 50.85 | 1.50 / 1.50 | loss | 1.49 / 1.50 | loss | 3 / 2 |
| compress-9-mixed-4m | vela | apple-zlib | 76.24 / 76.40 | 150.15 / 150.11 | 0.51 / 0.51 | win | 0.51 / 0.51 | win | 3 / 2 |
| compress-short-1-200 | vela | libdeflate | 60.80 / 60.64 | 61.00 / 61.10 | 1.00 / 0.99 | tie | 1.00 / 0.99 | tie | 3 / 2 |
| compress-short-1-200 | vela | apple-zlib | 60.80 / 60.64 | 57.46 / 57.48 | 1.06 / 1.06 | loss | 1.06 / 1.06 | loss | 3 / 2 |
| compress-short-1-1000 | vela | libdeflate | 16.35 / 16.36 | 15.90 / 15.90 | 1.03 / 1.03 | tie | 1.03 / 1.03 | tie | 3 / 2 |
| compress-short-1-1000 | vela | apple-zlib | 16.35 / 16.36 | 23.52 / 23.58 | 0.70 / 0.69 | win | 0.70 / 0.70 | win | 3 / 2 |
| compress-short-1-4096 | vela | libdeflate | 9.02 / 9.03 | 7.59 / 7.61 | 1.19 / 1.19 | loss | 1.18 / 1.18 | loss | 3 / 2 |
| compress-short-1-4096 | vela | apple-zlib | 9.02 / 9.03 | 12.93 / 12.94 | 0.70 / 0.70 | win | 0.71 / 0.71 | win | 3 / 2 |
| compress-short-6-200 | vela | libdeflate | 81.96 / 81.90 | 80.91 / 80.37 | 1.01 / 1.02 | tie | 1.01 / 1.02 | tie | 3 / 2 |
| compress-short-6-200 | vela | apple-zlib | 81.96 / 81.90 | 60.80 / 60.73 | 1.35 / 1.35 | loss | 1.35 / 1.35 | loss | 3 / 2 |
| compress-short-6-1000 | vela | libdeflate | 31.05 / 31.02 | 23.55 / 23.64 | 1.32 / 1.31 | loss | 1.31 / 1.31 | loss | 3 / 2 |
| compress-short-6-1000 | vela | apple-zlib | 31.05 / 31.02 | 30.02 / 30.02 | 1.03 / 1.03 | loss | 1.04 / 1.04 | loss | 3 / 2 |
| compress-short-6-4096 | vela | libdeflate | 22.81 / 22.80 | 13.51 / 13.52 | 1.69 / 1.69 | loss | 1.67 / 1.67 | loss | 3 / 3 |
| compress-short-6-4096 | vela | apple-zlib | 22.81 / 22.80 | 22.78 / 22.80 | 1.00 / 1.00 | tie | 1.00 / 1.00 | tie | 3 / 3 |
| compress-short-9-200 | vela | libdeflate | 124.32 / 124.33 | 82.24 / 81.83 | 1.51 / 1.52 | loss | 1.51 / 1.52 | loss | 3 / 3 |
| compress-short-9-200 | vela | apple-zlib | 124.32 / 124.33 | 60.83 / 60.91 | 2.04 / 2.04 | loss | 2.04 / 2.03 | loss | 3 / 3 |
| compress-short-9-1000 | vela | libdeflate | 50.73 / 50.75 | 24.54 / 24.61 | 2.07 / 2.06 | loss | 2.05 / 2.05 | loss | 3 / 3 |
| compress-short-9-1000 | vela | apple-zlib | 50.73 / 50.75 | 30.51 / 30.48 | 1.66 / 1.67 | loss | 1.65 / 1.66 | loss | 3 / 3 |
| compress-short-9-4096 | vela | libdeflate | 39.32 / 39.30 | 16.79 / 16.81 | 2.34 / 2.34 | loss | 2.31 / 2.30 | loss | 3 / 2 |
| compress-short-9-4096 | vela | apple-zlib | 39.32 / 39.30 | 25.90 / 25.94 | 1.52 / 1.52 | loss | 1.51 / 1.51 | loss | 3 / 2 |

## DEFLATE decompression

### Native programs, inflate

| Case | Vela | Rival | Vela CPU ms | Rival CPU ms | CPU ratio | CPU verdict | Wall ratio | Wall verdict | Load |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | --- | ---: |
| inflate-1-source | vela | rust-miniz | 28.83 / 28.89 | 118.08 / 118.59 | 0.24 / 0.24 | win | 0.25 / 0.25 | win | 3 / 2 |
| inflate-1-source | vela | rust-zlibrs | 28.83 / 28.89 | 57.47 / 57.53 | 0.50 / 0.50 | win | 0.51 / 0.51 | win | 3 / 2 |
| inflate-1-source | vela | blood | 28.83 / 28.89 | 27.43 / 27.43 | 1.05 / 1.05 | loss | 1.05 / 1.05 | loss | 3 / 2 |
| inflate-6-source | vela | rust-miniz | 25.62 / 25.69 | 105.75 / 105.54 | 0.24 / 0.24 | win | 0.25 / 0.25 | win | 3 / 2 |
| inflate-6-source | vela | rust-zlibrs | 25.62 / 25.69 | 51.88 / 51.96 | 0.49 / 0.49 | win | 0.50 / 0.50 | win | 3 / 2 |
| inflate-6-source | vela | blood | 25.62 / 25.69 | 23.95 / 24.02 | 1.07 / 1.07 | loss | 1.07 / 1.07 | loss | 3 / 2 |
| gunzip-6-source | vela | rust-miniz | 26.26 / 26.28 | 114.40 / 114.71 | 0.23 / 0.23 | win | 0.23 / 0.23 | win | 3 / 2 |
| gunzip-6-source | vela | rust-zlibrs | 26.26 / 26.28 | 54.08 / 54.01 | 0.49 / 0.49 | win | 0.49 / 0.49 | win | 3 / 2 |
| gunzip-6-source | vela | blood | 26.26 / 26.28 | 25.87 / 25.88 | 1.02 / 1.02 | tie | 1.01 / 1.02 | tie | 3 / 2 |
| stream-6-source | vela | rust-miniz | 26.66 / 26.68 | 113.97 / 114.09 | 0.23 / 0.23 | win | 0.24 / 0.24 | win | 3 / 2 |
| stream-6-source | vela | rust-zlibrs | 26.66 / 26.68 | 56.56 / 56.56 | 0.47 / 0.47 | win | 0.48 / 0.48 | win | 3 / 2 |
| stream-6-source | vela | blood | 26.66 / 26.68 | 51.09 / 51.07 | 0.52 / 0.52 | win | 0.53 / 0.53 | win | 3 / 2 |
| inflate-9-source | vela | rust-miniz | 25.60 / 25.56 | 102.87 / 103.40 | 0.25 / 0.25 | win | 0.25 / 0.25 | win | 3 / 3 |
| inflate-9-source | vela | rust-zlibrs | 25.60 / 25.56 | 52.59 / 52.62 | 0.49 / 0.49 | win | 0.49 / 0.49 | win | 3 / 3 |
| inflate-9-source | vela | blood | 25.60 / 25.56 | 23.64 / 23.67 | 1.08 / 1.08 | loss | 1.08 / 1.08 | loss | 3 / 3 |
| inflate-1-log | vela | rust-miniz | 21.87 / 21.87 | 74.03 / 74.66 | 0.30 / 0.29 | win | 0.30 / 0.30 | win | 3 / 3 |
| inflate-1-log | vela | rust-zlibrs | 21.87 / 21.87 | 44.40 / 44.42 | 0.49 / 0.49 | win | 0.50 / 0.50 | win | 3 / 3 |
| inflate-1-log | vela | blood | 21.87 / 21.87 | 18.70 / 18.72 | 1.17 / 1.17 | loss | 1.17 / 1.16 | loss | 3 / 3 |
| inflate-6-log | vela | rust-miniz | 18.27 / 18.26 | 60.79 / 61.09 | 0.30 / 0.30 | win | 0.31 / 0.31 | win | 3 / 3 |
| inflate-6-log | vela | rust-zlibrs | 18.27 / 18.26 | 39.22 / 39.20 | 0.47 / 0.47 | win | 0.48 / 0.48 | win | 3 / 3 |
| inflate-6-log | vela | blood | 18.27 / 18.26 | 17.87 / 17.83 | 1.02 / 1.02 | tie | 1.02 / 1.02 | tie | 3 / 3 |
| gunzip-6-log | vela | rust-miniz | 18.91 / 18.90 | 71.13 / 70.80 | 0.27 / 0.27 | win | 0.27 / 0.28 | win | 3 / 3 |
| gunzip-6-log | vela | rust-zlibrs | 18.91 / 18.90 | 41.31 / 41.32 | 0.46 / 0.46 | win | 0.47 / 0.47 | win | 3 / 3 |
| gunzip-6-log | vela | blood | 18.91 / 18.90 | 20.02 / 18.77 | 0.94 / 1.01 | undecided | 0.96 / 1.01 | undecided | 3 / 3 |
| stream-6-log | vela | rust-miniz | 18.96 / 18.92 | 70.16 / 70.26 | 0.27 / 0.27 | win | 0.28 / 0.27 | win | 3 / 3 |
| stream-6-log | vela | rust-zlibrs | 18.96 / 18.92 | 43.67 / 43.58 | 0.43 / 0.43 | win | 0.44 / 0.44 | win | 3 / 3 |
| stream-6-log | vela | blood | 18.96 / 18.92 | 39.19 / 39.12 | 0.48 / 0.48 | win | 0.49 / 0.49 | win | 3 / 3 |
| inflate-9-log | vela | rust-miniz | 18.64 / 18.57 | 56.95 / 57.00 | 0.33 / 0.33 | win | 0.34 / 0.33 | win | 3 / 3 |
| inflate-9-log | vela | rust-zlibrs | 18.64 / 18.57 | 38.20 / 38.10 | 0.49 / 0.49 | win | 0.50 / 0.50 | win | 3 / 3 |
| inflate-9-log | vela | blood | 18.64 / 18.57 | 19.25 / 19.17 | 0.97 / 0.97 | win | 0.97 / 0.97 | tie | 3 / 3 |
| inflate-1-table | vela | rust-miniz | 26.14 / 26.08 | 105.01 / 105.06 | 0.25 / 0.25 | win | 0.25 / 0.25 | win | 3 / 3 |
| inflate-1-table | vela | rust-zlibrs | 26.14 / 26.08 | 58.94 / 59.21 | 0.44 / 0.44 | win | 0.45 / 0.45 | win | 3 / 3 |
| inflate-1-table | vela | blood | 26.14 / 26.08 | 22.94 / 22.94 | 1.14 / 1.14 | loss | 1.14 / 1.14 | loss | 3 / 3 |
| inflate-6-table | vela | rust-miniz | 24.40 / 24.42 | 84.71 / 84.67 | 0.29 / 0.29 | win | 0.29 / 0.29 | win | 3 / 3 |
| inflate-6-table | vela | rust-zlibrs | 24.40 / 24.42 | 56.87 / 56.90 | 0.43 / 0.43 | win | 0.44 / 0.44 | win | 3 / 3 |
| inflate-6-table | vela | blood | 24.40 / 24.42 | 21.75 / 21.74 | 1.12 / 1.12 | loss | 1.12 / 1.12 | loss | 3 / 3 |
| inflate-9-table | vela | rust-miniz | 23.86 / 23.85 | 83.61 / 83.98 | 0.29 / 0.28 | win | 0.29 / 0.29 | win | 2 / 3 |
| inflate-9-table | vela | rust-zlibrs | 23.86 / 23.85 | 56.38 / 56.34 | 0.42 / 0.42 | win | 0.43 / 0.43 | win | 2 / 3 |
| inflate-9-table | vela | blood | 23.86 / 23.85 | 21.54 / 21.56 | 1.11 / 1.11 | loss | 1.11 / 1.10 | loss | 2 / 3 |
| inflate-1-events | vela | rust-miniz | 15.63 / 15.61 | 52.86 / 53.37 | 0.30 / 0.29 | win | 0.30 / 0.30 | win | 2 / 3 |
| inflate-1-events | vela | rust-zlibrs | 15.63 / 15.61 | 31.92 / 31.96 | 0.49 / 0.49 | win | 0.50 / 0.50 | win | 2 / 3 |
| inflate-1-events | vela | blood | 15.63 / 15.61 | 17.03 / 17.00 | 0.92 / 0.92 | win | 0.92 / 0.92 | win | 2 / 3 |
| inflate-6-events | vela | rust-miniz | 11.82 / 11.84 | 39.37 / 40.61 | 0.30 / 0.29 | win | 0.31 / 0.30 | win | 2 / 3 |
| inflate-6-events | vela | rust-zlibrs | 11.82 / 11.84 | 24.62 / 24.62 | 0.48 / 0.48 | win | 0.49 / 0.49 | win | 2 / 3 |
| inflate-6-events | vela | blood | 11.82 / 11.84 | 13.83 / 13.83 | 0.85 / 0.86 | win | 0.86 / 0.86 | win | 2 / 3 |
| inflate-9-events | vela | rust-miniz | 11.88 / 11.83 | 38.33 / 38.26 | 0.31 / 0.31 | win | 0.32 / 0.32 | win | 2 / 3 |
| inflate-9-events | vela | rust-zlibrs | 11.88 / 11.83 | 24.39 / 24.32 | 0.49 / 0.49 | win | 0.50 / 0.50 | win | 2 / 3 |
| inflate-9-events | vela | blood | 11.88 / 11.83 | 13.88 / 13.78 | 0.86 / 0.86 | win | 0.87 / 0.87 | win | 2 / 3 |
| inflate-1-macho | vela | rust-miniz | 76.90 / 76.76 | 164.24 / 164.04 | 0.47 / 0.47 | win | 0.47 / 0.47 | win | 2 / 3 |
| inflate-1-macho | vela | rust-zlibrs | 76.90 / 76.76 | 123.10 / 123.00 | 0.62 / 0.62 | win | 0.63 / 0.63 | win | 2 / 3 |
| inflate-1-macho | vela | blood | 76.90 / 76.76 | 67.61 / 67.56 | 1.14 / 1.14 | loss | 1.14 / 1.13 | loss | 2 / 3 |
| inflate-6-macho | vela | rust-miniz | 64.18 / 64.16 | 180.10 / 180.03 | 0.36 / 0.36 | win | 0.36 / 0.36 | win | 2 / 3 |
| inflate-6-macho | vela | rust-zlibrs | 64.18 / 64.16 | 121.30 / 121.12 | 0.53 / 0.53 | win | 0.53 / 0.53 | win | 2 / 3 |
| inflate-6-macho | vela | blood | 64.18 / 64.16 | 57.94 / 57.87 | 1.11 / 1.11 | loss | 1.11 / 1.11 | loss | 2 / 3 |
| inflate-9-macho | vela | rust-miniz | 64.67 / 64.60 | 178.21 / 177.91 | 0.36 / 0.36 | win | 0.37 / 0.37 | win | 2 / 4 |
| inflate-9-macho | vela | rust-zlibrs | 64.67 / 64.60 | 120.46 / 120.20 | 0.54 / 0.54 | win | 0.54 / 0.54 | win | 2 / 4 |
| inflate-9-macho | vela | blood | 64.67 / 64.60 | 58.26 / 58.24 | 1.11 / 1.11 | loss | 1.11 / 1.11 | loss | 2 / 4 |
| inflate-1-random | vela | rust-miniz | 2.66 / 2.60 | 2.36 / 2.29 | 1.13 / 1.13 | loss | 1.12 / 1.12 | loss | 2 / 4 |
| inflate-1-random | vela | rust-zlibrs | 2.66 / 2.60 | 2.35 / 2.33 | 1.13 / 1.12 | loss | 1.12 / 1.11 | loss | 2 / 4 |
| inflate-1-random | vela | blood | 2.66 / 2.60 | 2.38 / 2.32 | 1.12 / 1.12 | loss | 1.11 / 1.12 | loss | 2 / 4 |
| inflate-6-random | vela | rust-miniz | 2.61 / 2.59 | 2.34 / 2.31 | 1.12 / 1.12 | loss | 1.11 / 1.12 | loss | 2 / 4 |
| inflate-6-random | vela | rust-zlibrs | 2.61 / 2.59 | 2.37 / 2.33 | 1.10 / 1.11 | loss | 1.09 / 1.11 | loss | 2 / 4 |
| inflate-6-random | vela | blood | 2.61 / 2.59 | 2.38 / 2.32 | 1.10 / 1.11 | loss | 1.10 / 1.12 | loss | 2 / 4 |
| inflate-9-random | vela | rust-miniz | 2.62 / 2.57 | 2.35 / 2.32 | 1.12 / 1.11 | loss | 1.11 / 1.10 | loss | 2 / 4 |
| inflate-9-random | vela | rust-zlibrs | 2.62 / 2.57 | 2.36 / 2.35 | 1.11 / 1.10 | loss | 1.11 / 1.10 | loss | 2 / 4 |
| inflate-9-random | vela | blood | 2.62 / 2.57 | 2.38 / 2.34 | 1.10 / 1.10 | loss | 1.11 / 1.10 | loss | 2 / 4 |
| inflate-1-mixed | vela | rust-miniz | 37.36 / 37.35 | 113.83 / 112.94 | 0.33 / 0.33 | win | 0.33 / 0.34 | win | 2 / 4 |
| inflate-1-mixed | vela | rust-zlibrs | 37.36 / 37.35 | 67.87 / 67.86 | 0.55 / 0.55 | win | 0.56 / 0.56 | win | 2 / 4 |
| inflate-1-mixed | vela | blood | 37.36 / 37.35 | 34.18 / 34.20 | 1.09 / 1.09 | loss | 1.09 / 1.09 | loss | 2 / 4 |
| inflate-6-mixed | vela | rust-miniz | 33.05 / 33.02 | 107.05 / 107.20 | 0.31 / 0.31 | win | 0.31 / 0.31 | win | 2 / 4 |
| inflate-6-mixed | vela | rust-zlibrs | 33.05 / 33.02 | 63.98 / 63.93 | 0.52 / 0.52 | win | 0.52 / 0.52 | win | 2 / 4 |
| inflate-6-mixed | vela | blood | 33.05 / 33.02 | 30.67 / 30.63 | 1.08 / 1.08 | loss | 1.08 / 1.08 | loss | 2 / 4 |
| gunzip-6-mixed | vela | rust-miniz | 33.69 / 33.62 | 116.51 / 116.17 | 0.29 / 0.29 | win | 0.29 / 0.29 | win | 2 / 4 |
| gunzip-6-mixed | vela | rust-zlibrs | 33.69 / 33.62 | 66.12 / 66.02 | 0.51 / 0.51 | win | 0.52 / 0.52 | win | 2 / 4 |
| gunzip-6-mixed | vela | blood | 33.69 / 33.62 | 33.09 / 31.41 | 1.02 / 1.07 | undecided | 1.02 / 1.07 | undecided | 2 / 4 |
| stream-6-mixed | vela | rust-miniz | 33.95 / 33.98 | 115.96 / 115.69 | 0.29 / 0.29 | win | 0.30 / 0.30 | win | 2 / 5 |
| stream-6-mixed | vela | rust-zlibrs | 33.95 / 33.98 | 69.00 / 69.03 | 0.49 / 0.49 | win | 0.50 / 0.50 | win | 2 / 5 |
| stream-6-mixed | vela | blood | 33.95 / 33.98 | 67.26 / 67.32 | 0.50 / 0.50 | win | 0.51 / 0.51 | win | 2 / 5 |
| inflate-9-mixed | vela | rust-miniz | 31.84 / 31.82 | 103.93 / 103.96 | 0.31 / 0.31 | win | 0.31 / 0.31 | win | 2 / 6 |
| inflate-9-mixed | vela | rust-zlibrs | 31.84 / 31.82 | 63.12 / 63.01 | 0.50 / 0.51 | win | 0.51 / 0.51 | win | 2 / 6 |
| inflate-9-mixed | vela | blood | 31.84 / 31.82 | 30.02 / 30.02 | 1.06 / 1.06 | loss | 1.07 / 1.07 | loss | 2 / 6 |
| inflate-6-message1k | vela | rust-miniz | 25.80 / 25.78 | 57.47 / 57.55 | 0.45 / 0.45 | win | 0.45 / 0.45 | win | 2 / 6 |
| inflate-6-message1k | vela | rust-zlibrs | 25.80 / 25.78 | 31.68 / 31.75 | 0.81 / 0.81 | win | 0.82 / 0.82 | win | 2 / 6 |
| inflate-6-message1k | vela | blood | 25.80 / 25.78 | 26.39 / 26.38 | 0.98 / 0.98 | tie | 0.98 / 0.98 | tie | 2 / 6 |
| inflate-6-message16k | vela | rust-miniz | 10.49 / 10.49 | 15.93 / 15.90 | 0.66 / 0.66 | win | 0.67 / 0.67 | win | 2 / 6 |
| inflate-6-message16k | vela | rust-zlibrs | 10.49 / 10.49 | 14.26 / 14.25 | 0.74 / 0.74 | win | 0.75 / 0.75 | win | 2 / 6 |
| inflate-6-message16k | vela | blood | 10.49 / 10.49 | 8.11 / 8.09 | 1.29 / 1.30 | loss | 1.28 / 1.28 | loss | 2 / 6 |

### Libraries in another language, inflate

| Case | Vela | Rival | Vela CPU ms | Rival CPU ms | CPU ratio | CPU verdict | Wall ratio | Wall verdict | Load |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | --- | ---: |
| inflate-1-source | vela | libdeflate | 28.83 / 28.89 | 35.64 / 35.69 | 0.81 / 0.81 | win | 0.81 / 0.82 | win | 3 / 2 |
| inflate-1-source | vela | apple-zlib | 28.83 / 28.89 | 46.02 / 46.09 | 0.63 / 0.63 | win | 0.63 / 0.63 | win | 3 / 2 |
| inflate-6-source | vela | libdeflate | 25.62 / 25.69 | 31.25 / 31.28 | 0.82 / 0.82 | win | 0.82 / 0.83 | win | 3 / 2 |
| inflate-6-source | vela | apple-zlib | 25.62 / 25.69 | 41.98 / 42.05 | 0.61 / 0.61 | win | 0.62 / 0.62 | win | 3 / 2 |
| gunzip-6-source | vela | libdeflate | 26.26 / 26.28 | 32.09 / 32.07 | 0.82 / 0.82 | win | 0.82 / 0.82 | win | 3 / 2 |
| gunzip-6-source | vela | apple-zlib | 26.26 / 26.28 | 43.46 / 43.56 | 0.60 / 0.60 | win | 0.61 / 0.61 | win | 3 / 2 |
| stream-6-source | vela | apple-zlib | 26.66 / 26.68 | 46.05 / 46.22 | 0.58 / 0.58 | win | 0.58 / 0.58 | win | 3 / 2 |
| inflate-9-source | vela | libdeflate | 25.60 / 25.56 | 31.77 / 31.72 | 0.81 / 0.81 | win | 0.81 / 0.81 | win | 3 / 3 |
| inflate-9-source | vela | apple-zlib | 25.60 / 25.56 | 42.67 / 42.91 | 0.60 / 0.60 | win | 0.61 / 0.60 | win | 3 / 3 |
| inflate-1-log | vela | libdeflate | 21.87 / 21.87 | 25.59 / 25.63 | 0.85 / 0.85 | win | 0.86 / 0.86 | win | 3 / 3 |
| inflate-1-log | vela | apple-zlib | 21.87 / 21.87 | 33.24 / 33.30 | 0.66 / 0.66 | win | 0.67 / 0.66 | win | 3 / 3 |
| inflate-6-log | vela | libdeflate | 18.27 / 18.26 | 20.54 / 20.55 | 0.89 / 0.89 | win | 0.89 / 0.89 | win | 3 / 3 |
| inflate-6-log | vela | apple-zlib | 18.27 / 18.26 | 29.57 / 29.48 | 0.62 / 0.62 | win | 0.63 / 0.63 | win | 3 / 3 |
| gunzip-6-log | vela | libdeflate | 18.91 / 18.90 | 21.40 / 21.39 | 0.88 / 0.88 | win | 0.89 / 0.89 | win | 3 / 3 |
| gunzip-6-log | vela | apple-zlib | 18.91 / 18.90 | 30.99 / 31.04 | 0.61 / 0.61 | win | 0.62 / 0.62 | win | 3 / 3 |
| stream-6-log | vela | apple-zlib | 18.96 / 18.92 | 33.19 / 33.10 | 0.57 / 0.57 | win | 0.58 / 0.58 | win | 3 / 3 |
| inflate-9-log | vela | libdeflate | 18.64 / 18.57 | 21.18 / 21.11 | 0.88 / 0.88 | win | 0.89 / 0.88 | win | 3 / 3 |
| inflate-9-log | vela | apple-zlib | 18.64 / 18.57 | 29.35 / 29.20 | 0.64 / 0.64 | win | 0.65 / 0.65 | win | 3 / 3 |
| inflate-1-table | vela | libdeflate | 26.14 / 26.08 | 36.86 / 36.85 | 0.71 / 0.71 | win | 0.72 / 0.71 | win | 3 / 3 |
| inflate-1-table | vela | apple-zlib | 26.14 / 26.08 | 47.12 / 47.14 | 0.55 / 0.55 | win | 0.56 / 0.56 | win | 3 / 3 |
| inflate-6-table | vela | libdeflate | 24.40 / 24.42 | 30.91 / 30.92 | 0.79 / 0.79 | win | 0.79 / 0.80 | win | 3 / 3 |
| inflate-6-table | vela | apple-zlib | 24.40 / 24.42 | 43.98 / 44.08 | 0.55 / 0.55 | win | 0.56 / 0.56 | win | 3 / 3 |
| inflate-9-table | vela | libdeflate | 23.86 / 23.85 | 30.66 / 30.66 | 0.78 / 0.78 | win | 0.78 / 0.78 | win | 2 / 3 |
| inflate-9-table | vela | apple-zlib | 23.86 / 23.85 | 43.48 / 43.41 | 0.55 / 0.55 | win | 0.56 / 0.56 | win | 2 / 3 |
| inflate-1-events | vela | libdeflate | 15.63 / 15.61 | 17.98 / 17.95 | 0.87 / 0.87 | win | 0.88 / 0.88 | win | 2 / 3 |
| inflate-1-events | vela | apple-zlib | 15.63 / 15.61 | 24.06 / 24.07 | 0.65 / 0.65 | win | 0.66 / 0.66 | win | 2 / 3 |
| inflate-6-events | vela | libdeflate | 11.82 / 11.84 | 14.00 / 13.96 | 0.84 / 0.85 | win | 0.85 / 0.86 | win | 2 / 3 |
| inflate-6-events | vela | apple-zlib | 11.82 / 11.84 | 18.82 / 19.02 | 0.63 / 0.62 | win | 0.64 / 0.64 | win | 2 / 3 |
| inflate-9-events | vela | libdeflate | 11.88 / 11.83 | 13.71 / 13.58 | 0.87 / 0.87 | win | 0.88 / 0.88 | win | 2 / 3 |
| inflate-9-events | vela | apple-zlib | 11.88 / 11.83 | 18.59 / 18.62 | 0.64 / 0.64 | win | 0.65 / 0.65 | win | 2 / 3 |
| inflate-1-macho | vela | libdeflate | 76.90 / 76.76 | 84.00 / 83.92 | 0.92 / 0.91 | win | 0.92 / 0.92 | win | 2 / 3 |
| inflate-1-macho | vela | apple-zlib | 76.90 / 76.76 | 95.92 / 95.93 | 0.80 / 0.80 | win | 0.80 / 0.80 | win | 2 / 3 |
| inflate-6-macho | vela | libdeflate | 64.18 / 64.16 | 87.83 / 87.80 | 0.73 / 0.73 | win | 0.73 / 0.73 | win | 2 / 3 |
| inflate-6-macho | vela | apple-zlib | 64.18 / 64.16 | 96.84 / 96.53 | 0.66 / 0.66 | win | 0.67 / 0.67 | win | 2 / 3 |
| inflate-9-macho | vela | libdeflate | 64.67 / 64.60 | 87.10 / 87.06 | 0.74 / 0.74 | win | 0.75 / 0.74 | win | 2 / 4 |
| inflate-9-macho | vela | apple-zlib | 64.67 / 64.60 | 95.93 / 95.76 | 0.67 / 0.67 | win | 0.68 / 0.68 | win | 2 / 4 |
| inflate-1-random | vela | libdeflate | 2.66 / 2.60 | 2.19 / 2.12 | 1.21 / 1.23 | loss | 1.19 / 1.20 | loss | 2 / 4 |
| inflate-1-random | vela | apple-zlib | 2.66 / 2.60 | 2.18 / 2.13 | 1.22 / 1.22 | loss | 1.20 / 1.20 | loss | 2 / 4 |
| inflate-6-random | vela | libdeflate | 2.61 / 2.59 | 2.18 / 2.15 | 1.20 / 1.20 | loss | 1.16 / 1.20 | loss | 2 / 4 |
| inflate-6-random | vela | apple-zlib | 2.61 / 2.59 | 2.17 / 2.12 | 1.20 / 1.22 | loss | 1.19 / 1.21 | loss | 2 / 4 |
| inflate-9-random | vela | libdeflate | 2.62 / 2.57 | 2.17 / 2.14 | 1.21 / 1.20 | loss | 1.19 / 1.19 | loss | 2 / 4 |
| inflate-9-random | vela | apple-zlib | 2.62 / 2.57 | 2.15 / 2.13 | 1.22 / 1.21 | loss | 1.20 / 1.19 | loss | 2 / 4 |
| inflate-1-mixed | vela | libdeflate | 37.36 / 37.35 | 43.66 / 43.67 | 0.86 / 0.86 | win | 0.86 / 0.86 | win | 2 / 4 |
| inflate-1-mixed | vela | apple-zlib | 37.36 / 37.35 | 53.45 / 53.37 | 0.70 / 0.70 | win | 0.70 / 0.71 | win | 2 / 4 |
| inflate-6-mixed | vela | libdeflate | 33.05 / 33.02 | 41.75 / 41.78 | 0.79 / 0.79 | win | 0.80 / 0.80 | win | 2 / 4 |
| inflate-6-mixed | vela | apple-zlib | 33.05 / 33.02 | 51.31 / 51.27 | 0.64 / 0.64 | win | 0.65 / 0.65 | win | 2 / 4 |
| gunzip-6-mixed | vela | libdeflate | 33.69 / 33.62 | 42.61 / 42.55 | 0.79 / 0.79 | win | 0.80 / 0.80 | win | 2 / 4 |
| gunzip-6-mixed | vela | apple-zlib | 33.69 / 33.62 | 52.85 / 52.78 | 0.64 / 0.64 | win | 0.64 / 0.64 | win | 2 / 4 |
| stream-6-mixed | vela | apple-zlib | 33.95 / 33.98 | 55.50 / 55.50 | 0.61 / 0.61 | win | 0.62 / 0.62 | win | 2 / 5 |
| inflate-9-mixed | vela | libdeflate | 31.84 / 31.82 | 40.87 / 40.85 | 0.78 / 0.78 | win | 0.78 / 0.78 | win | 2 / 6 |
| inflate-9-mixed | vela | apple-zlib | 31.84 / 31.82 | 50.30 / 50.47 | 0.63 / 0.63 | win | 0.64 / 0.64 | win | 2 / 6 |
| inflate-6-message1k | vela | libdeflate | 25.80 / 25.78 | 24.83 / 24.80 | 1.04 / 1.04 | loss | 1.04 / 1.04 | loss | 2 / 6 |
| inflate-6-message1k | vela | apple-zlib | 25.80 / 25.78 | 33.45 / 33.47 | 0.77 / 0.77 | win | 0.78 / 0.77 | win | 2 / 6 |
| inflate-6-message16k | vela | libdeflate | 10.49 / 10.49 | 8.22 / 8.25 | 1.28 / 1.27 | loss | 1.27 / 1.26 | loss | 2 / 6 |
| inflate-6-message16k | vela | apple-zlib | 10.49 / 10.49 | 10.03 / 10.04 | 1.05 / 1.05 | loss | 1.05 / 1.04 | loss | 2 / 6 |

## CRC-32 and Adler-32

### Native programs, checksum

| Case | Vela | Rival | Vela CPU ms | Rival CPU ms | CPU ratio | CPU verdict | Wall ratio | Wall verdict | Load |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | --- | ---: |
| crc32-16MiB | vela | rust | 29.21 / 29.42 | 32.93 / 32.86 | 0.89 / 0.90 | win | 0.89 / 0.90 | win | 2 / 7 |
| crc32-16MiB | vela | blood | 29.21 / 29.42 | 32.05 / 32.74 | 0.91 / 0.90 | win | 0.92 / 0.90 | win | 2 / 7 |
| adler32-16MiB | vela | rust | 30.87 / 30.82 | 61.92 / 61.83 | 0.50 / 0.50 | win | 0.50 / 0.50 | win | 2 / 7 |

### Libraries in another language, checksum

| Case | Vela | Rival | Vela CPU ms | Rival CPU ms | CPU ratio | CPU verdict | Wall ratio | Wall verdict | Load |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | --- | ---: |
| crc32-16MiB | vela | libdeflate | 29.21 / 29.42 | 35.65 / 35.67 | 0.82 / 0.82 | win | 0.82 / 0.83 | win | 2 / 7 |
| crc32-16MiB | vela | apple-zlib | 29.21 / 29.42 | 64.93 / 64.84 | 0.45 / 0.45 | win | 0.46 / 0.46 | win | 2 / 7 |
| adler32-16MiB | vela | libdeflate | 30.87 / 30.82 | 40.73 / 40.70 | 0.76 / 0.76 | win | 0.76 / 0.76 | win | 2 / 7 |
| adler32-16MiB | vela | apple-zlib | 30.87 / 30.82 | 128.65 / 128.64 | 0.24 / 0.24 | win | 0.24 / 0.24 | win | 2 / 7 |

## Parallel work over many files

### Native programs, batch

| Case | Vela | Rival | Vela CPU ms | Rival CPU ms | CPU ratio | CPU verdict | Wall ratio | Wall verdict | Load |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | --- | ---: |
| hash few | vela | rust rayon | 2.13 / 2.08 | 5.53 / 4.63 | 0.39 / 0.45 | win (noisy) | 1.37 / 1.41 | loss | 7 / 7 |
| hash few | vela | blood pool | 2.13 / 2.08 | 3.76 / 2.74 | 0.57 / 0.76 | win (noisy) | 1.45 / 1.49 | loss | 7 / 7 |
| hash few | vela | rust one | 2.13 / 2.08 | 1.33 / 1.31 | 1.61 / 1.58 | loss | 1.62 / 1.62 | loss | 7 / 7 |
| hash few | vela one | rust rayon | 1.21 / 1.18 | 5.53 / 4.63 | 0.22 / 0.26 | win (noisy) | 0.81 / 0.82 | win | 7 / 7 |
| hash few | vela one | blood pool | 1.21 / 1.18 | 3.76 / 2.74 | 0.32 / 0.43 | win (noisy) | 0.85 / 0.87 | win | 7 / 7 |
| hash few | vela one | rust one | 1.21 / 1.18 | 1.33 / 1.31 | 0.91 / 0.90 | win | 0.95 / 0.94 | win | 7 / 7 |
| hash tiny | vela | rust rayon | 2166.4 / 2171.8 | 2193.7 / 2178.7 | 0.99 / 1.00 | tie | 0.98 / 0.99 | tie | 7 / 7 |
| hash tiny | vela | blood pool | 2166.4 / 2171.8 | 2181.5 / 2176.2 | 0.99 / 1.00 | tie | 0.98 / 0.98 | tie | 7 / 7 |
| hash tiny | vela | rust one | 2166.4 / 2171.8 | 167.2 / 167.3 | 12.96 / 12.99 | loss | 1.30 / 1.30 | loss | 7 / 7 |
| hash tiny | vela | rust 6 workers | 2166.4 / 2171.8 | 692.9 / 692.1 | 3.13 / 3.14 | loss | 1.84 / 1.86 | loss | 7 / 7 |
| hash tiny | vela | blood 6 workers | 2166.4 / 2171.8 | 702.5 / 700.1 | 3.08 / 3.10 | loss | 1.82 / 1.84 | loss | 7 / 7 |
| hash tiny | vela one | rust rayon | 173.2 / 173.9 | 2193.7 / 2178.7 | 0.08 / 0.08 | win | 0.78 / 0.79 | win | 7 / 7 |
| hash tiny | vela one | blood pool | 173.2 / 173.9 | 2181.5 / 2176.2 | 0.08 / 0.08 | win | 0.78 / 0.79 | win | 7 / 7 |
| hash tiny | vela one | rust one | 173.2 / 173.9 | 167.2 / 167.3 | 1.04 / 1.04 | inconclusive | 1.04 / 1.04 | inconclusive | 7 / 7 |
| hash tiny | vela one | rust 6 workers | 173.2 / 173.9 | 692.9 / 692.1 | 0.25 / 0.25 | win | 1.47 / 1.48 | loss | 7 / 7 |
| hash tiny | vela one | blood 6 workers | 173.2 / 173.9 | 702.5 / 700.1 | 0.25 / 0.25 | win | 1.45 / 1.46 | loss | 7 / 7 |
| hash tiny | vela 6 workers | rust rayon | 718.9 / 716.9 | 2193.7 / 2178.7 | 0.33 / 0.33 | win | 0.54 / 0.54 | win | 7 / 7 |
| hash tiny | vela 6 workers | blood pool | 718.9 / 716.9 | 2181.5 / 2176.2 | 0.33 / 0.33 | win | 0.55 / 0.54 | win | 7 / 7 |
| hash tiny | vela 6 workers | rust one | 718.9 / 716.9 | 167.2 / 167.3 | 4.30 / 4.29 | loss | 0.72 / 0.72 | win | 7 / 7 |
| hash tiny | vela 6 workers | rust 6 workers | 718.9 / 716.9 | 692.9 / 692.1 | 1.04 / 1.04 | undecided | 1.03 / 1.03 | tie | 7 / 7 |
| hash tiny | vela 6 workers | blood 6 workers | 718.9 / 716.9 | 702.5 / 700.1 | 1.02 / 1.02 | tie | 1.02 / 1.02 | tie | 7 / 7 |
| hash mixed | vela | rust rayon | 432.8 / 440.6 | 474.8 / 475.7 | 0.91 / 0.93 | undecided | 0.81 / 0.82 | win | 7 / 8 |
| hash mixed | vela | blood pool | 432.8 / 440.6 | 466.3 / 467.5 | 0.93 / 0.94 | undecided | 0.98 / 1.00 | tie | 7 / 8 |
| hash mixed | vela | rust one | 432.8 / 440.6 | 136.1 / 135.2 | 3.18 / 3.26 | loss | 0.35 / 0.36 | win | 7 / 8 |
| hash mixed | vela | rust 6 workers | 432.8 / 440.6 | 215.7 / 215.7 | 2.01 / 2.04 | loss (noisy) | 0.77 / 0.78 | win | 7 / 8 |
| hash mixed | vela | blood 6 workers | 432.8 / 440.6 | 191.7 / 191.2 | 2.26 / 2.30 | loss | 1.39 / 1.42 | loss | 7 / 8 |
| hash mixed | vela one | rust rayon | 160.4 / 160.7 | 474.8 / 475.7 | 0.34 / 0.34 | win | 2.68 / 2.69 | loss | 7 / 8 |
| hash mixed | vela one | blood pool | 160.4 / 160.7 | 466.3 / 467.5 | 0.34 / 0.34 | win | 3.26 / 3.26 | loss | 7 / 8 |
| hash mixed | vela one | rust one | 160.4 / 160.7 | 136.1 / 135.2 | 1.18 / 1.19 | loss | 1.18 / 1.19 | loss | 7 / 8 |
| hash mixed | vela one | rust 6 workers | 160.4 / 160.7 | 215.7 / 215.7 | 0.74 / 0.75 | win (noisy) | 2.56 / 2.57 | loss | 7 / 8 |
| hash mixed | vela one | blood 6 workers | 160.4 / 160.7 | 191.7 / 191.2 | 0.84 / 0.84 | win | 4.63 / 4.65 | loss | 7 / 8 |
| hash mixed | vela 6 workers | rust rayon | 229.7 / 238.2 | 474.8 / 475.7 | 0.48 / 0.50 | win | 0.80 / 0.81 | win | 7 / 8 |
| hash mixed | vela 6 workers | blood pool | 229.7 / 238.2 | 466.3 / 467.5 | 0.49 / 0.51 | win | 0.97 / 0.98 | tie | 7 / 8 |
| hash mixed | vela 6 workers | rust one | 229.7 / 238.2 | 136.1 / 135.2 | 1.69 / 1.76 | loss | 0.35 / 0.36 | win | 7 / 8 |
| hash mixed | vela 6 workers | rust 6 workers | 229.7 / 238.2 | 215.7 / 215.7 | 1.06 / 1.10 | inconclusive (noisy) | 0.76 / 0.77 | win | 7 / 8 |
| hash mixed | vela 6 workers | blood 6 workers | 229.7 / 238.2 | 191.7 / 191.2 | 1.20 / 1.25 | loss | 1.38 / 1.39 | loss | 7 / 8 |
| copy tiny | vela | rust rayon | 2229.6 / 2226.7 | 2235.5 / 2232.6 | 1.00 / 1.00 | tie | 0.98 / 0.98 | tie | 7 / 7 |
| copy tiny | vela | blood pool | 2229.6 / 2226.7 | 2217.7 / 2207.4 | 1.01 / 1.01 | tie | 0.98 / 0.99 | tie | 7 / 7 |
| copy tiny | vela | rust one | 2229.6 / 2226.7 | 146.0 / 146.1 | 15.27 / 15.24 | loss | 1.53 / 1.53 | loss | 7 / 7 |
| copy tiny | vela | rust windows | 2229.6 / 2226.7 | 2097.0 / 2109.6 | 1.06 / 1.06 | loss | 1.01 / 1.00 | tie | 7 / 7 |
| copy tiny | vela | blood windows | 2229.6 / 2226.7 | 2188.3 / 2184.2 | 1.02 / 1.02 | tie | 0.98 / 0.98 | tie | 7 / 7 |
| copy tiny | vela | rust 6 workers | 2229.6 / 2226.7 | 705.6 / 707.5 | 3.16 / 3.15 | loss | 1.85 / 1.85 | loss | 7 / 7 |
| copy tiny | vela | blood 6 workers | 2229.6 / 2226.7 | 709.7 / 712.6 | 3.14 / 3.12 | loss | 1.84 / 1.83 | loss | 7 / 7 |
| copy tiny | vela one | rust rayon | 146.3 / 146.8 | 2235.5 / 2232.6 | 0.07 / 0.07 | win | 0.64 / 0.64 | win | 7 / 7 |
| copy tiny | vela one | blood pool | 146.3 / 146.8 | 2217.7 / 2207.4 | 0.07 / 0.07 | win | 0.64 / 0.65 | win | 7 / 7 |
| copy tiny | vela one | rust one | 146.3 / 146.8 | 146.0 / 146.1 | 1.00 / 1.00 | tie | 1.00 / 1.01 | tie | 7 / 7 |
| copy tiny | vela one | rust windows | 146.3 / 146.8 | 2097.0 / 2109.6 | 0.07 / 0.07 | win | 0.66 / 0.66 | win | 7 / 7 |
| copy tiny | vela one | blood windows | 146.3 / 146.8 | 2188.3 / 2184.2 | 0.07 / 0.07 | win | 0.64 / 0.65 | win | 7 / 7 |
| copy tiny | vela one | rust 6 workers | 146.3 / 146.8 | 705.6 / 707.5 | 0.21 / 0.21 | win | 1.21 / 1.22 | loss | 7 / 7 |
| copy tiny | vela one | blood 6 workers | 146.3 / 146.8 | 709.7 / 712.6 | 0.21 / 0.21 | win | 1.21 / 1.21 | loss | 7 / 7 |
| copy tiny | vela 6 workers | rust rayon | 735.6 / 736.6 | 2235.5 / 2232.6 | 0.33 / 0.33 | win | 0.54 / 0.54 | win | 7 / 7 |
| copy tiny | vela 6 workers | blood pool | 735.6 / 736.6 | 2217.7 / 2207.4 | 0.33 / 0.33 | win | 0.54 / 0.55 | win | 7 / 7 |
| copy tiny | vela 6 workers | rust one | 735.6 / 736.6 | 146.0 / 146.1 | 5.04 / 5.04 | loss | 0.84 / 0.84 | win | 7 / 7 |
| copy tiny | vela 6 workers | rust windows | 735.6 / 736.6 | 2097.0 / 2109.6 | 0.35 / 0.35 | win | 0.55 / 0.55 | win | 7 / 7 |
| copy tiny | vela 6 workers | blood windows | 735.6 / 736.6 | 2188.3 / 2184.2 | 0.34 / 0.34 | win | 0.54 / 0.54 | win | 7 / 7 |
| copy tiny | vela 6 workers | rust 6 workers | 735.6 / 736.6 | 705.6 / 707.5 | 1.04 / 1.04 | loss | 1.02 / 1.02 | tie | 7 / 7 |
| copy tiny | vela 6 workers | blood 6 workers | 735.6 / 736.6 | 709.7 / 712.6 | 1.04 / 1.03 | undecided | 1.01 / 1.01 | tie | 7 / 7 |
| copy large | vela | rust rayon | 96.45 / 96.98 | 81.29 / 80.67 | 1.19 / 1.20 | loss (noisy) | 2.38 / 2.38 | loss | 7 / 6 |
| copy large | vela | blood pool | 96.45 / 96.98 | 75.80 / 75.10 | 1.27 / 1.29 | loss (noisy) | 2.44 / 2.48 | loss | 7 / 6 |
| copy large | vela | rust one | 96.45 / 96.98 | 21.16 / 21.31 | 4.56 / 4.55 | loss (noisy) | 1.35 / 1.34 | loss | 7 / 6 |
| copy large | vela | rust windows | 96.45 / 96.98 | 69.63 / 70.53 | 1.39 / 1.38 | loss (noisy) | 2.91 / 2.93 | loss | 7 / 6 |
| copy large | vela | blood windows | 96.45 / 96.98 | 64.80 / 65.26 | 1.49 / 1.49 | loss (noisy) | 3.08 / 3.08 | loss | 7 / 6 |
| copy large | vela one | rust rayon | 25.52 / 25.49 | 81.29 / 80.67 | 0.31 / 0.32 | win | 2.13 / 2.11 | loss | 7 / 6 |
| copy large | vela one | blood pool | 25.52 / 25.49 | 75.80 / 75.10 | 0.34 / 0.34 | win | 2.18 / 2.20 | loss | 7 / 6 |
| copy large | vela one | rust one | 25.52 / 25.49 | 21.16 / 21.31 | 1.21 / 1.20 | loss | 1.20 / 1.19 | loss | 7 / 6 |
| copy large | vela one | rust windows | 25.52 / 25.49 | 69.63 / 70.53 | 0.37 / 0.36 | win | 2.60 / 2.60 | loss | 7 / 6 |
| copy large | vela one | blood windows | 25.52 / 25.49 | 64.80 / 65.26 | 0.39 / 0.39 | win | 2.75 / 2.73 | loss | 7 / 6 |
| scale tiny 1 | vela | rust rayon | 166.2 / 167.0 | 158.7 / 159.1 | 1.05 / 1.05 | loss | 1.05 / 1.05 | loss | 7 / 6 |
| scale tiny 1 | vela | blood pool | 166.2 / 167.0 | 159.0 / 159.0 | 1.05 / 1.05 | loss | 1.05 / 1.05 | loss | 7 / 6 |
| scale tiny 4 | vela | rust rayon | 348.1 / 348.2 | 264.9 / 267.8 | 1.31 / 1.30 | loss | 1.25 / 1.23 | loss | 6 / 6 |
| scale tiny 4 | vela | blood pool | 348.1 / 348.2 | 267.9 / 268.1 | 1.30 / 1.30 | loss | 1.24 / 1.24 | loss | 6 / 6 |
| scale tiny 6 | vela | rust rayon | 722.7 / 720.5 | 694.2 / 696.4 | 1.04 / 1.03 | loss | 1.04 / 1.03 | undecided | 6 / 5 |
| scale tiny 6 | vela | blood pool | 722.7 / 720.5 | 701.2 / 703.3 | 1.03 / 1.02 | undecided | 1.02 / 1.02 | tie | 6 / 5 |
| scale tiny 10 | vela | rust rayon | 2173.2 / 2167.2 | 2196.2 / 2189.9 | 0.99 / 0.99 | tie | 0.98 / 0.98 | tie | 7 / 5 |
| scale tiny 10 | vela | blood pool | 2173.2 / 2167.2 | 2175.5 / 2173.4 | 1.00 / 1.00 | tie | 0.99 / 0.98 | tie | 7 / 5 |
| scale mixed 1 | vela | rust rayon | 157.1 / 157.2 | 132.1 / 132.3 | 1.19 / 1.19 | loss | 1.19 / 1.19 | loss | 7 / 4 |
| scale mixed 1 | vela | blood pool | 157.1 / 157.2 | 132.2 / 132.5 | 1.19 / 1.19 | loss | 1.19 / 1.18 | loss | 7 / 4 |
| scale mixed 4 | vela | rust rayon | 183.1 / 183.4 | 147.7 / 147.9 | 1.24 / 1.24 | loss | 0.87 / 0.87 | win | 7 / 3 |
| scale mixed 4 | vela | blood pool | 183.1 / 183.4 | 152.0 / 152.0 | 1.20 / 1.21 | loss | 1.26 / 1.26 | loss | 7 / 3 |
| scale mixed 6 | vela | rust rayon | 240.3 / 240.7 | 216.7 / 216.3 | 1.11 / 1.11 | undecided | 0.77 / 0.77 | win | 6 / 3 |
| scale mixed 6 | vela | blood pool | 240.3 / 240.7 | 195.5 / 195.7 | 1.23 / 1.23 | loss (noisy) | 1.37 / 1.28 | loss | 6 / 3 |
| scale mixed 10 | vela | rust rayon | 432.4 / 435.2 | 469.7 / 481.8 | 0.92 / 0.90 | win | 0.81 / 0.81 | win | 6 / 3 |
| scale mixed 10 | vela | blood pool | 432.4 / 435.2 | 474.4 / 477.6 | 0.91 / 0.91 | win | 0.96 / 0.96 | inconclusive | 6 / 3 |

### Whole tools, batch

| Case | Vela | Rival | Vela CPU ms | Rival CPU ms | CPU ratio | CPU verdict | Wall ratio | Wall verdict | Load |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | --- | ---: |
| search mixed | vela | ripgrep | 543.9 / 544.7 | 594.5 / 596.1 | 0.91 / 0.91 | win | 0.88 / 0.89 | win | 6 / 3 |
| search mixed | vela one | ripgrep | 101.2 / 101.2 | 594.5 / 596.1 | 0.17 / 0.17 | win | 1.50 / 1.51 | loss | 6 / 3 |

## Startup and the homepage tasks as whole programs

### Native programs, homepage

| Case | Vela | Rival | Vela CPU ms | Rival CPU ms | CPU ratio | CPU verdict | Wall ratio | Wall verdict | Load |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | --- | ---: |
| startup | vela | blood | 0.84 / 0.81 | 0.89 / 0.86 | 0.94 / 0.94 | win | 0.98 / 0.97 | tie | 6 / 3 |
| startup | vela | c | 0.84 / 0.81 | 0.75 / 0.72 | 1.12 / 1.12 | loss | 1.11 / 1.10 | loss | 6 / 3 |
| startup | vela | rust | 0.84 / 0.81 | 0.93 / 0.90 | 0.90 / 0.90 | win | 0.95 / 0.94 | win | 6 / 3 |
| regex log | vela | rust | 12.19 / 11.95 | 32.03 / 31.94 | 0.38 / 0.37 | win | 0.40 / 0.39 | win | 5 / 3 |
| regex log | vela | blood | 12.19 / 11.95 | 14.22 / 14.16 | 0.86 / 0.84 | win | 0.87 / 0.85 | win | 5 / 3 |
| search source | vela | rust | 50.99 / 50.61 | 39.41 / 39.33 | 1.29 / 1.29 | loss | 1.29 / 1.28 | loss | 5 / 3 |
| search source | vela | blood | 50.99 / 50.61 | 40.12 / 40.12 | 1.27 / 1.26 | loss | 1.27 / 1.26 | loss | 5 / 3 |
| count folder | vela | rust | 138.2 / 137.0 | 133.8 / 131.7 | 1.03 / 1.04 | inconclusive | 1.03 / 1.04 | inconclusive | 5 / 3 |
| count folder | vela | rust 6 workers | 138.2 / 137.0 | 689.5 / 687.7 | 0.20 / 0.20 | win | 1.11 / 1.11 | loss | 5 / 3 |
| count folder | vela | blood | 138.2 / 137.0 | 134.9 / 131.5 | 1.02 / 1.04 | undecided | 1.02 / 1.04 | undecided | 5 / 3 |
| sum column | vela | rust | 12.71 / 12.70 | 8.45 / 8.41 | 1.50 / 1.51 | loss | 1.50 / 1.50 | loss | 5 / 3 |
| filter json | vela | rust | 6.29 / 6.30 | 10.44 / 10.46 | 0.60 / 0.60 | win | 0.63 / 0.63 | win | 5 / 3 |

### Whole tools, homepage

| Case | Vela | Rival | Vela CPU ms | Rival CPU ms | CPU ratio | CPU verdict | Wall ratio | Wall verdict | Load |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | --- | ---: |
| regex log | vela | ripgrep | 12.19 / 11.95 | 31.59 / 31.46 | 0.39 / 0.38 | win | 0.40 / 0.39 | win | 5 / 3 |
| regex log | vela | BSD grep | 12.19 / 11.95 | 456.14 / 455.78 | 0.03 / 0.03 | win | 0.03 / 0.03 | win | 5 / 3 |
| search source | vela | ripgrep | 50.99 / 50.61 | 46.32 / 46.30 | 1.10 / 1.09 | loss | 1.10 / 1.09 | loss | 5 / 3 |
| count folder | vela | ripgrep | 138.2 / 137.0 | 150.0 / 148.2 | 0.92 / 0.92 | inconclusive | 0.92 / 0.93 | inconclusive | 5 / 3 |
| sum column | vela | blood bawk2 | 12.71 / 12.70 | 14.94 / 14.91 | 0.85 / 0.85 | win | 0.87 / 0.87 | win | 5 / 3 |
| filter json | vela | blood bjq | 6.29 / 6.30 | 15.00 / 14.96 | 0.42 / 0.42 | win | 0.45 / 0.45 | win | 5 / 3 |

## gzip and gunzip as whole programs

### Native programs, archive

| Case | Vela | Rival | Vela CPU ms | Rival CPU ms | CPU ratio | CPU verdict | Wall ratio | Wall verdict | Load |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | --- | ---: |
| gzip -1 log | vela | rust | 30.55 / 30.50 | 30.13 / 30.08 | 1.01 / 1.01 | tie | 1.02 / 1.02 | tie | 4 / 2 |
| gzip -6 log | vela | rust | 89.07 / 89.14 | 91.02 / 91.08 | 0.98 / 0.98 | tie | 0.98 / 0.98 | tie | 4 / 3 |
| gzip -9 log | vela | rust | 252.6 / 252.5 | 152.9 / 152.9 | 1.65 / 1.65 | loss | 1.65 / 1.65 | loss | 4 / 2 |
| gunzip log | vela | rust | 8.75 / 8.73 | 14.04 / 13.97 | 0.62 / 0.63 | win | 0.66 / 0.66 | win | 4 / 2 |
| gzip -1 source | vela | rust | 28.28 / 28.23 | 19.31 / 19.25 | 1.46 / 1.47 | loss | 1.46 / 1.46 | loss | 3 / 3 |
| gzip -6 source | vela | rust | 83.97 / 84.05 | 88.44 / 88.42 | 0.95 / 0.95 | win | 0.95 / 0.95 | win | 3 / 3 |
| gzip -9 source | vela | rust | 218.3 / 218.4 | 129.6 / 129.6 | 1.69 / 1.68 | loss | 1.68 / 1.68 | loss | 3 / 3 |
| gunzip source | vela | rust | 7.17 / 7.07 | 10.38 / 10.33 | 0.69 / 0.68 | win | 0.73 / 0.72 | win | 3 / 3 |
| gzip -1 binary | vela | rust | 22.53 / 22.56 | 42.05 / 42.10 | 0.54 / 0.54 | win | 0.55 / 0.55 | win | 3 / 3 |
| gzip -6 binary | vela | rust | 102.97 / 103.02 | 78.04 / 77.85 | 1.32 / 1.32 | loss | 1.32 / 1.32 | loss | 3 / 3 |
| gzip -9 binary | vela | rust | 162.2 / 162.4 | 138.8 / 138.9 | 1.17 / 1.17 | loss | 1.17 / 1.17 | loss | 3 / 3 |
| gunzip binary | vela | rust | 9.72 / 9.71 | 14.18 / 14.16 | 0.69 / 0.69 | win | 0.71 / 0.72 | win | 3 / 3 |

### Whole tools, archive

| Case | Vela | Rival | Vela CPU ms | Rival CPU ms | CPU ratio | CPU verdict | Wall ratio | Wall verdict | Load |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | --- | ---: |
| gzip -1 log | vela | libdeflate-gzip | 30.55 / 30.50 | 28.32 / 28.31 | 1.08 / 1.08 | loss | 1.08 / 1.08 | loss | 4 / 2 |
| gzip -1 log | vela | gzip | 30.55 / 30.50 | 56.51 / 56.55 | 0.54 / 0.54 | win | 0.55 / 0.55 | win | 4 / 2 |
| gzip -6 log | vela | libdeflate-gzip | 89.07 / 89.14 | 80.66 / 80.67 | 1.10 / 1.10 | loss | 1.10 / 1.10 | loss | 4 / 3 |
| gzip -6 log | vela | gzip | 89.07 / 89.14 | 156.23 / 156.07 | 0.57 / 0.57 | win | 0.57 / 0.57 | win | 4 / 3 |
| gzip -9 log | vela | libdeflate-gzip | 252.6 / 252.5 | 377.8 / 378.3 | 0.67 / 0.67 | win | 0.67 / 0.67 | win | 4 / 2 |
| gzip -9 log | vela | gzip | 252.6 / 252.5 | 510.6 / 510.6 | 0.49 / 0.49 | win | 0.50 / 0.50 | win | 4 / 2 |
| gunzip log | vela | libdeflate-gzip | 8.75 / 8.73 | 8.13 / 8.12 | 1.08 / 1.08 | loss | 1.10 / 1.10 | loss | 4 / 2 |
| gunzip log | vela | gzip | 8.75 / 8.73 | 10.58 / 10.53 | 0.83 / 0.83 | win | 0.89 / 0.89 | undecided | 4 / 2 |
| gzip -1 source | vela | libdeflate-gzip | 28.28 / 28.23 | 16.79 / 16.73 | 1.68 / 1.69 | loss | 1.66 / 1.67 | loss | 3 / 3 |
| gzip -1 source | vela | gzip | 28.28 / 28.23 | 28.90 / 28.88 | 0.98 / 0.98 | tie | 0.99 / 0.99 | tie | 3 / 3 |
| gzip -6 source | vela | libdeflate-gzip | 83.97 / 84.05 | 59.53 / 59.46 | 1.41 / 1.41 | loss | 1.41 / 1.41 | loss | 3 / 3 |
| gzip -6 source | vela | gzip | 83.97 / 84.05 | 120.81 / 120.75 | 0.70 / 0.70 | win | 0.70 / 0.70 | win | 3 / 3 |
| gzip -9 source | vela | libdeflate-gzip | 218.3 / 218.4 | 380.6 / 380.8 | 0.57 / 0.57 | win | 0.57 / 0.57 | win | 3 / 3 |
| gzip -9 source | vela | gzip | 218.3 / 218.4 | 664.0 / 664.0 | 0.33 / 0.33 | win | 0.33 / 0.33 | win | 3 / 3 |
| gunzip source | vela | libdeflate-gzip | 7.17 / 7.07 | 6.28 / 6.20 | 1.14 / 1.14 | loss | 1.17 / 1.17 | loss | 3 / 3 |
| gunzip source | vela | gzip | 7.17 / 7.07 | 6.77 / 6.74 | 1.06 / 1.05 | loss | 1.15 / 1.13 | loss | 3 / 3 |
| gzip -1 binary | vela | libdeflate-gzip | 22.53 / 22.56 | 38.00 / 38.05 | 0.59 / 0.59 | win | 0.60 / 0.60 | win | 3 / 3 |
| gzip -1 binary | vela | gzip | 22.53 / 22.56 | 54.87 / 54.87 | 0.41 / 0.41 | win | 0.42 / 0.42 | win | 3 / 3 |
| gzip -6 binary | vela | libdeflate-gzip | 102.97 / 103.02 | 51.25 / 51.28 | 2.01 / 2.01 | loss | 1.99 / 1.99 | loss | 3 / 3 |
| gzip -6 binary | vela | gzip | 103.0 / 103.0 | 201.8 / 202.1 | 0.51 / 0.51 | win | 0.51 / 0.51 | win | 3 / 3 |
| gzip -9 binary | vela | libdeflate-gzip | 162.19 / 162.38 | 57.59 / 57.51 | 2.82 / 2.82 | loss | 2.79 / 2.80 | loss | 3 / 3 |
| gzip -9 binary | vela | gzip | 162.2 / 162.4 | 205.2 / 204.8 | 0.79 / 0.79 | win | 0.79 / 0.80 | win | 3 / 3 |
| gunzip binary | vela | libdeflate-gzip | 9.72 / 9.71 | 8.38 / 8.36 | 1.16 / 1.16 | loss | 1.18 / 1.18 | loss | 3 / 3 |
| gunzip binary | vela | gzip | 9.72 / 9.71 | 9.99 / 9.97 | 0.97 / 0.97 | tie | 1.04 / 1.04 | loss | 3 / 3 |
