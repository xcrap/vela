Write a program that shows when meeting rooms are busy during one day.

`./app FILE` reads `FILE`. Each line is a booking with a room, a start time and an end time, separated by single spaces, for example `atlas 09:00 10:30`.

- A room name is 1 to 16 lowercase ASCII letters or digits.
- Times have the form `HH:MM` with two digits each, from `00:00` to `23:59`. An end time may also be `24:00`.
- The end is later than the start.
- Empty lines are skipped. The last line may end without a line break. Bookings can be in any order.

Print one line per room, in ascending byte order of the name. The line holds the name, the number of minutes in which the room is busy and the busy periods in ascending order, separated by single spaces. A period is written as `09:00-10:30`. Bookings of one room that overlap, or where one ends exactly when the next starts, form a single period.

A file without bookings prints nothing and succeeds.

It is an error if the program does not receive exactly one argument, if `FILE` cannot be read or if a line that is not empty breaks a rule above. For a bad line, the message must contain `line N`, where `N` is the number of the first bad line. Counting starts at 1 and includes empty lines.
