#!/bin/sh
# From the repository root, build isolated scalar variants without changing the checkout.
set -eu
case "${1-}" in
    ""|--build-only) ;;
    *) echo "usage: sh replay.sh [--build-only]" >&2; exit 2 ;;
esac
export VELA_DRIVER=self-hosted
scripts=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
printf 'Working directory: %s\n' "$work"
git archive 446c9633ca280080672731e73aca147750aacdb3 | tar -xf - -C "$work"
mkdir -p "$work/.build/check-kernels"
cp "$scripts/pair.py" "$scripts/worker.py" "$scripts/link.sh" "$scripts/trial.c" "$work/.build/"
(
    cd "$work"
    python3 -B -c "from pathlib import Path; from bench.run import build; build(Path('.build/check-kernels').resolve())"
)
p=packages/vela/native
while read -r name rev digest <&3
do
    # Write fresh files so the compiler sees new mtimes for each variant.
    for file in x86loop.vel x86indexed.vel x86choose.vel x86bytes.vel x86fill.vel
    do
        git show "$rev:$p/$file" > "$work/$p/$file"
    done
    (
        cd "$work"
        python3 -B .build/worker.py "$name"
        printf '%s  %s\n' "$digest" ".build/$name/program.o" | sha256sum -c -
        sh .build/link.sh "$name"
        cmp ".build/base/program.s" ".build/$name/program.s"
    )
done 3<<'REVISIONS'
base 446c9633ca280080672731e73aca147750aacdb3 e9f2121fb3b0f1564b022bc2825995c116474786709e865d47b1be3070ef92a7
r1 2983e3cdcbdddd8bac7664474b3f717f399fe550 5da80e09c8281b6456b57d0944198dab7db9ea32591d942addf66db3a7bc1b42
r2 37f40f027560610777260fac0f4f3f529de06466 a85ad2611f9ac179aab57a59bf14af8faf486d399a70238472a3134ff2c77825
r3 d1f78edf140126edf850ac73ba32edfe484ec501 504c0d4acf272781c26ca6baed104e86d4f07a79711af72eaab6125ac2caa0bb
r4 d8810b207e12eca93a8337128c082ef8f0286771 ce702130d3fbb3a6e68e8d20af26a3c7eec37214331d096659463e7ac984c05c
r5 8d1493c8f1186feaf3ae2fcd2b108594027e0ef9 3ccfd16ad925d65fcbe6a71d0d2e74412651781b8745a9b701f10041e54f6244
r6 5b54e9e10ce7b8e77e4ee2a9695ee7b6609b49a0 6ac9eb00b73304b76d69be45b967f5cb16c32d7b377dc319cfcd41ad025a4aa4
r7 0e4899a7a249983ab638a6038daa0254732ed4da e818ea357ed9bbe0eefe841b0ef4e016ea351b7335cff1876b81bdd9e0e010e2
trim 7b53668e9d96cfe957afbac81b1c60527ce5385d c6752ec67957261c7c9589023af94cddce0685fd2dc14c60318bab11efc9aa08
r8 9b5520b29f9cd908dfe83112812578adad372dba 0f02a7b9fc7a406b278d9223bcc77772887f00e52d63ac806f733ce37e9fd42a
r9 63c6e3170ab44f9f4e3f5656af3be90767c4728a da57953bde76736d419bb20b10a418bc61b457a430d402f377772094ab9a0d00
r10 85c40e19d2d376477ffd1c2df4dfe29c89a4637f 5515d0ac787986d842bb89f4a42efece208c47959361579801e4d7ea203b1e20
REVISIONS
cd "$work/.build"
if [ "${1-}" = --build-only ]; then exit 0; fi
pair() {
    python3 -B pair.py "$@" > "$1-$2.json"
}
pair base r3 24 6 window hailstone heap
pair base r7 24 6 window hailstone heap packets
pair r2 r3 24 6 heap
pair r2 r4 24 6 heap
pair r3 r4 24 6 heap
pair r6 r7 24 6 packets
pair base r10 24 6 window hailstone heap signed packets
pair r5 r6 24 6 hailstone
pair trim r8 24 6 window signed
pair r8 r9 24 6 signed
pair r9 r10 24 6 packets
