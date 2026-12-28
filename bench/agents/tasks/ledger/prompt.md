The program in this folder applies batches of transfers to a set of accounts. `./app FILE` prints one line for each rejected batch and then the final balances. Users report these problems:

- After a rejected batch, some balances have changed.
- A transfer from an account to itself creates money.

Find the causes and fix them. This is how the program should behave:

- `FILE` starts with the accounts, one per line, as `NAME BALANCE`. The first empty line ends the list. Every line after it is a batch. If there is no empty line, there are no batches.
- A name is 1 to 20 lowercase ASCII letters. Names are unique. Balances and amounts are 1 to 12 decimal digits.
- A batch is one or more transfers separated by `,`. A transfer has the form `FROM>TO:AMOUNT`, for example `ana>rui:50,rui>eva:20`. There are no spaces in a batch.
- The transfers of a batch are applied from left to right. A transfer may use money received earlier in the same batch.
- A transfer needs a balance of at least `AMOUNT` in `FROM`. This also applies if `FROM` and `TO` are the same account, and such a transfer changes nothing.
- If any transfer of a batch cannot be made, the whole batch is rejected and has no effect. The program prints `rejected N`, where `N` is the number of the batch, starting at 1. Later batches are still applied.
- At the end the program prints every account as `NAME BALANCE`, in the order of the file.

It is an error if the program does not receive exactly one argument, if `FILE` cannot be read, if a line breaks the format or if a batch names an unknown account. For a bad line, the message must contain `line N`, where `N` is the number of the first bad line in the file, counting every line from 1. An empty line after the first one is a bad line. The last line may end without a line break. A program that finds an error prints nothing to standard output.
