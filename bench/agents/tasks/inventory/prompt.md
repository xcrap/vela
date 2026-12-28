The program in this folder reports the stock of a shop. `./app FILE MIN` reads one item per line from `FILE`, for example `A1;Desk lamp;12`, with the fields SKU, name and quantity. It prints one line per item, a line with the total and a line with the items that run low:

```
A1 Desk lamp 12
B7 Chair 3
total 15
low: B7
```

The shop now reserves units for customers. Change the program as follows:

- A line can have a fourth field with the number of reserved units, for example `A1;Desk lamp;12;3`. A line with three fields is still valid and means that nothing is reserved.
- More units reserved than the quantity is an error in that line.
- The available units of an item are its quantity minus its reserved units. An item line now shows the SKU, the name, the quantity, the reserved units and the available units: `A1 Desk lamp 12 3 9`.
- The total line shows the sums of the same three numbers: `total 15 3 12`.
- An item now runs low if its available units, not its quantity, are below `MIN`.

Everything else stays as it is:

- A SKU is 1 to 8 uppercase ASCII letters or digits and appears only once in the file. A name is not empty and may contain any character except `;`. A quantity, a number of reserved units and `MIN` are 1 to 6 decimal digits.
- Items are printed in the order of the file. The `low:` line lists their SKUs in the same order, separated by `, `. If no item runs low, the line is `low: none`. Without items the program prints only the total and `low: none`.
- Empty lines are skipped. The last line may end without a line break.
- It is an error if the program does not receive exactly two arguments, if `MIN` is not valid, if `FILE` cannot be read or if a line that is not empty breaks a rule. For a bad line, the message must contain `line N`, where `N` is the number of the first bad line, counting every line from 1.
