#!/bin/sh
# Count tracked Vela source without reading the working tree or submodules.
# Code means a physical line that is neither blank nor a // comment.
set -eu
[ "$#" -le 1 ] || { echo "usage: $0 [REV]" >&2; exit 2; }
CDPATH= cd "$(dirname "$0")/.."
tree=$(git rev-parse --verify --end-of-options "${1-HEAD}^{tree}")
export LC_ALL=C

awk -v tree="$tree" -F '\t' '
function add(scope) {
    files[scope]++
    total[scope] += physical
    code[scope] += source
}
function report(scope) {
    printf "%s\t%d\t%d\t%d\n", scope, files[scope], total[scope], code[scope]
}
BEGIN {
    list = "git ls-tree -r " tree
    while ((list | getline) > 0) {
        if ($1 !~ /^100(644|755) blob [0-9a-f]+$/) continue
        path = $2
        gsub(/^"|"$/, "", path)
        if (path !~ /\.vel$/) continue

        # Use the blob ID, never a filename, in the shell command.
        split($1, meta, " ")
        blob = "git cat-file blob " meta[3]
        physical = source = 0
        while ((blob | getline line) > 0) {
            physical++
            if (line !~ /^[[:space:]]*($|\/\/)/) source++
        }
        if (close(blob)) exit 1
        add("all parent .vel")
        if (path ~ /(^|\/)(seed|tests|snapshots)\// ||
            path ~ /(^|\/)(test|probe|test_[^\/]*|[^\/]*_(test|tests|cases|probe))\.vel$/) continue
        add("parent without tests")
        if (path ~ /^(bench|examples|site|docs)\//) continue
        add("parent implementation")
        if (path ~ /^packages\/vela\/bootstrap\//) add("bootstrap")
        else if (path ~ /^packages\/vela\/native\//) add("native")
        else if (path ~ /^packages\/vela\/src\/runtime\//) add("runtime")
        else continue
        if (path !~ /\/src\/runtime\//) add("bootstrap + native")
        add("packages/vela")
    }
    if (close(list)) exit 1
    print "scope\tfiles\tphysical\tcode"
    report("bootstrap")
    report("native")
    report("bootstrap + native")
    report("runtime")
    report("packages/vela")
    report("parent implementation")
    report("parent without tests")
    report("all parent .vel")
}
'
