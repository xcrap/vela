The program in this folder applies one operation to a sequence of bytes. `./app FILE OPERATION` reads `FILE`, which holds the bytes as hexadecimal digits in either case with an optional line break at the end. It prints the result as one line of lowercase hexadecimal digits. An empty result is an empty line. The program knows two operations:

- `reverse` puts the bytes in the opposite order.
- `xor:N` combines every byte with `N`, from 0 to 255, by exclusive or.

Change the program so that it accepts 1 to 16 operations, `./app FILE OPERATION...`, and applies them from left to right. Each operation works on the result of the previous one. Add these operations:

- `drop:N` removes the first `N` bytes. `N` is from 0 to 65536. It is an error if there are fewer than `N` bytes.
- `repeat:N` replaces the bytes with `N` copies of them, one after the other. `N` is from 1 to 100.
- `pack` compresses runs of equal bytes. Each run becomes two bytes, its length and the repeated byte. A run is as long as possible but at most 255 bytes. A longer run continues in another pair.
- `unpack` does the opposite: it reads pairs of a length and a byte. It is an error if the number of bytes is odd or if a length is 0.

It is an error if the sequence in `FILE`, or the result of any operation, is longer than 65536 bytes (131072 digits). Numbers in operations are written with decimal digits only.

It is an error if the program receives no operation or more than 16, if `FILE` cannot be read or breaks a rule above, or if an operation is unknown, has an invalid number or cannot be applied. For an error in an operation, the message must contain `operation N`, where `N` is the position of the first such operation, starting at 1. A program that finds an error prints nothing to standard output.
