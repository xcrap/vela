#!/bin/sh
set -eu
d="$PWD/.build"
libs="$PWD/.build/check-kernels"
for variant in "$@"; do
    obj="$d/$variant/program.o"
    cc -O3 -march=native -std=c11 -Ibench -I"$libs" "$d/trial.c" "$obj" -Xlinker -T -Xlinker "$obj.ld" "$libs/librust.a" "$libs/libblood.a" -Wl,--gc-sections -lm -ldl -pthread -o "$d/$variant/trial"
    for row in window hailstone heap; do "$d/$variant/trial" "$row" 0 0; done
done
