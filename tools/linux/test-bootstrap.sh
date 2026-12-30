#!/bin/sh
# Exercise the Linux ARM64 linker, standalone parser and bootstrap compiler.
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
cd "$root"
bootstrap=packages/vela/bootstrap

export VELA_REFERENCE_ARM64=1 QEMU_LD_PREFIX=/
./vela bootstrap-link
VELA_LINKER="$root/.build/vela-link" sh "$bootstrap/native/build.sh"
sh "$bootstrap/native/test.sh"

# Both use the hosted entry ABI. The core compiler has its own kernel and
# entry point, checked by core/test.py on every reproduced executable.
python3 -B - <<'PY'
from pathlib import Path
import sys
import unittest

sys.path.insert(0, "packages/vela/tests")
from hosted_http import audit

for name in ("vela-link", "vela-front"):
    audit(unittest.TestCase(), Path(".build") / name)
    print(f"Verified standalone ARM64 ELF for {name}")
PY

if [ "${VELA_DRIVER-}" = legacy ]; then
    # Retain the independent historical comparison when requested.
    sh "$bootstrap/core/build.sh" seed
    compare=$root/.build/vela-linux
    unset VELA_DRIVER
else
    VELA_DRIVER=reference ./vela bootstrap
    compare=$root/vela
fi
sh "$bootstrap/core/build.sh" rebuild
python3 -B "$bootstrap/core/test.py"
VELA_COMPARE_SEED="$compare" python3 -B "$bootstrap/core/modules_test.py"
VELA_COMPARE_SEED="$compare" python3 -B "$bootstrap/core/project_test.py"
python3 -B "$bootstrap/core/protocol_test.py"
for suite in decimal lowering values arena files linux services bundle diagnostic symbols selfhost; do
    python3 -B "$bootstrap/core/${suite}_test.py"
done
echo "Linux ARM64 bootstrap checks passed"
