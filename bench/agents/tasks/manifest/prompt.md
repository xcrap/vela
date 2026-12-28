Write a program that lists the text files in a folder and saves the list.

`./app DIR OUT` looks at every file inside the folder `DIR` and its subfolders, at any depth. It considers only files whose names end in `.txt`. For each of them it writes one line to the file `OUT` with these parts, separated by single spaces:

1. the path of the file relative to `DIR`, with `/` between folders
2. its size in bytes
3. its number of lines

A line ends with a line feed. If the file does not end with one, the text after the last line feed counts as a line too. An empty file has 0 lines.

The lines in `OUT` are in ascending byte order of the complete relative path. If `OUT` already exists, it is replaced. After writing it, the program prints `N files, B bytes` with the number of listed files and the sum of their sizes. The wording is the same for one file: `1 files, 3 bytes`. If there are no such files, `OUT` is empty and the program prints `0 files, 0 bytes`.

`OUT` is never inside `DIR`. There are no links in `DIR`, and file names contain no spaces or line breaks.

It is an error if the program does not receive exactly two arguments, if `DIR` does not exist, if a listed file is not valid UTF-8 or if `OUT` cannot be written. When there is an error in `DIR`, `OUT` is neither created nor changed.
