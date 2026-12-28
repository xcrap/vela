Write a program that decodes a binary message.

`./app FILE` reads `FILE`, which holds the message as hexadecimal digits in either case. Spaces and line breaks are ignored wherever they appear. The first digit of each pair is the high half of the byte.

The message is a sequence of frames. Each frame has these parts:

1. one byte with the type
2. one byte with the payload length, from 0 to 255
3. the payload
4. one byte with the checksum, which is the sum of the type, the length and every payload byte, modulo 256

Print one line per frame:

- Type 1 is text. The payload may only contain bytes from 0x20 to 0x7e. Print `text`, one space and the payload. If the payload is empty, print only `text`.
- Type 2 is a number. The payload is 1 to 8 bytes, an unsigned integer with the most significant byte first. Print `number`, one space and the value in decimal.
- Type 3 is raw data. Print `raw`, one space and the payload length in decimal. If the payload is not empty, add one space and the payload as lowercase hexadecimal digits.

A message without frames prints nothing and succeeds.

It is an error if the program does not receive exactly one argument, if `FILE` cannot be read, or if it holds an odd number of digits or any other character. It is also an error if a frame is cut short, has an unknown type or a wrong checksum, or breaks a rule for its type. For an error in a frame, the message must contain `offset N`, where `N` is the position in the message of the first byte of that frame, in decimal and counted in bytes from 0. A program that finds an error prints nothing to standard output, even if earlier frames were valid.
