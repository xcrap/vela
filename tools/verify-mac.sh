#!/bin/sh
# Run from a native Apple Silicon checkout. Keep all raw reports in .build.
set -eu
cd "$(dirname "$0")/.."
if [ "$(uname -sm)" != 'Darwin arm64' ]; then
    echo 'This verification requires native Apple Silicon macOS.' >&2
    exit 1
fi
mkdir -p .build
work=$(mktemp -d "$PWD/.build/verify-mac.XXXXXXXX")
reports=$work/reports
echo "Verification directory $work"
./vela --version
./vela bootstrap
export VELA_STAGE=2
status=0
python3 -B bench/suite.py "$reports" --repeat-full --repeat-apps --repeat-web || status=$?
case $status in
    0|2) ;;
    *) echo "Suite stopped. Partial reports remain in $work." >&2; exit "$status" ;;
esac
test -s "$reports/full-repeat.json" || { echo 'Incomplete suite.' >&2; exit 1; }
python3 -B bench/audit.py "$reports"
if [ "$status" = 2 ]; then
    echo 'All reports were written. At least one strict performance comparison missed.' >&2
fi
exit "$status"
