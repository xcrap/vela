Write a calculator for whole numbers.

`./app EXPRESSION` evaluates one expression and prints its value in decimal, with a leading `-` if it is negative.

- A number is one or more decimal digits with a value from 0 to 9223372036854775807.
- The operators are `+`, `-`, `*`, `/` and `%`. `*`, `/` and `%` bind more tightly than `+` and `-`. Operators of the same strength are applied from left to right.
- Division rounds towards zero. The remainder has the sign of the left operand, so `-7 / 2` is `-3` and `-7 % 2` is `-1`. The remainder by `-1` is always 0.
- A `-` in front of a number, a parenthesis or another such `-` changes the sign of what follows and binds more tightly than every operator above. There is no `+` sign.
- Parentheses group as usual. At least 100 nested levels must work.
- Spaces may appear anywhere except inside a number. No other whitespace is allowed.

Every value, including intermediate ones, must lie between -9223372036854775808 and 9223372036854775807.

It is an error if the program does not receive exactly one argument, if the expression does not follow these rules, if a value leaves that range or if a division or remainder has a zero on the right.
