#!/bin/sh
# One runtime assembled by the standalone Vela ELF linker. The app has its
# own memory and file limits, independent of the tools which built it.
set -eu
case "$0" in */*) here=${0%/*} ;; *) here=. ;; esac
cat "$here/hosted.s" "$here/kernel.s" "$here/arena.s" "$here/collections.s" "$here/io.s" \
    "$here/values.s" "$here/checks.s" "$here/files.s"
sh "$here/linux.sh"
cat "$here/services.s" "$here/reactor.s" "$here/jobs.s" "$here/pool.s"
