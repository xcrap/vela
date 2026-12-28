Write a program that totals a list of expenses.

`./app FILE` reads `FILE`. Each line describes one expense with three fields separated by `;`, for example `2026-03-14;travel;12.50`.

- The date has the form `YYYY-MM-DD`: four digits, two digits and two digits. The month is from 01 to 12 and the day from 01 to 31. No further calendar check is made.
- The category is 1 to 20 lowercase ASCII letters.
- The amount is an optional `-` for a refund, 1 to 9 digits, a `.` and exactly 2 digits.
- Empty lines are skipped. The last line may end without a line break.

Print one line per category with its name, one space and the sum of its amounts, in the order in which the categories first appear. Then print a last line with `total` and the sum of all amounts. Sums always have two decimals and at least one digit before the point, with a leading `-` if they are below zero, for example `-0.50`. A file without expenses prints only `total 0.00`.

It is an error if the program does not receive exactly one argument, if `FILE` cannot be read or if a line that is not empty breaks a rule above. For a bad line, the message must contain `line N`, where `N` is the number of the first bad line. Counting starts at 1 and includes empty lines.
