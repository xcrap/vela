The program in this folder wraps text to a given width. `./app FILE WIDTH` reads `FILE` and prints it with lines of at most `WIDTH` characters. Users report these problems:

- Lines with accented letters are broken too early. With width 9, `São Jorge` should fit on one line.
- The last word of a file is missing if the file does not end with a line break.
- Paragraphs that were separated by one blank line run together.

Find the causes and fix them. This is how the program should behave:

- A word is a run of characters other than spaces and line feeds. Any other character, such as a tab, is part of a word.
- A paragraph is a group of lines that are not blank. A blank line is empty or holds only spaces. One or more blank lines separate two paragraphs. Blank lines before the first paragraph and after the last one are ignored.
- The words of a paragraph are printed in order, with one space between words on the same line. Each line holds as many words as fit in `WIDTH` characters. One Unicode code point counts as one character.
- A word longer than `WIDTH` goes on a line of its own and is not split.
- Exactly one empty line is printed between two paragraphs. A file without words prints nothing.
- `WIDTH` is a decimal integer from 1 to 200, written with digits only.

It is an error if the program does not receive exactly two arguments, if `WIDTH` is not valid or if `FILE` cannot be read.
