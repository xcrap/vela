The program in this folder summarizes the requests to a web site. `./app FILE` reads one request per line from `FILE`, for example `/home 200 12`, with the path, the status and the duration in milliseconds. It prints one line per path with the number of requests, the number of errors and the average duration:

```
/home hits=3 errors=1 avg=11
/api hits=1 errors=1 avg=40
```

Change the program as follows:

- Every summary also shows the longest duration of the path. A text line ends with it: `/home hits=3 errors=1 avg=11 max=21`.
- `./app FILE --json` prints the same data as JSON on a single line without spaces between its parts:

```
{"paths":[{"path":"/home","hits":3,"errors":1,"avg":11,"max":21},{"path":"/api","hits":1,"errors":1,"avg":40,"max":40}],"total":4}
```

- `total` is the number of requests in the file. Without requests the output is `{"paths":[],"total":0}`.
- In JSON, a `"` in a path is written as `\"` and a `\` as `\\`. All other characters are written as they are. The file contains no control characters other than line feeds.

Everything else stays as it is:

- A path is one or more characters other than spaces. The status is three digits from 100 to 599. The duration is 1 to 7 decimal digits. The parts are separated by single spaces.
- Paths are listed in the order in which they first appear. A status from 500 to 599 is an error. The average is rounded down.
- Empty lines are skipped. The last line may end without a line break. Without requests, the text output is empty.
- It is an error if the arguments are not `FILE` or `FILE --json`, if `FILE` cannot be read or if a line that is not empty breaks a rule. For a bad line, the message must contain `line N`, where `N` is the number of the first bad line, counting every line from 1.
