"""Schedule two independent four-input batches using the pinned NEON provider."""
from hashlib import sha256
from pathlib import Path
import platform
import sys

VERSION = "1.8.9"
DIGEST = "c866a4eb93e29cbb20288a227dadeb4b44644ce2ae8a5d2af5c049f6f6265dc6"
LABEL = "1.8.9 (C, paired NEON x4, single thread)"
HEADERS = ("blake3.h", "blake3_impl.h")
SOURCES = ("blake3.c", "blake3_dispatch.c", "blake3_neon.c", "blake3_portable.c")


def prepare(crate, folder):
    original = Path(crate["manifest_path"]).parent / "c"
    stock = original, f"{crate['version']} (stock C)"
    if (platform.system() != "Darwin" or platform.machine() != "arm64"
            or sys.byteorder != "little" or crate["version"] != VERSION):
        return stock
    files = {name: (original / name).read_bytes() for name in sorted(HEADERS + SOURCES)}
    digest = sha256()
    for name, data in files.items():
        digest.update(name.encode() + b"\0" + sha256(data).digest())
    if digest.hexdigest() != DIGEST:
        return stock

    # Change the batch limit and the runtime selection together. The original
    # one- and four-input paths still handle smaller batches and all tails.
    local = folder / "blake3-provider"
    local.mkdir()
    for name, data in files.items():
        (local / name).write_bytes(data)
    for name, old, new in (
        ("blake3_impl.h", "#define MAX_SIMD_DEGREE 4", "#define MAX_SIMD_DEGREE 8"),
        ("blake3_dispatch.c", "#if BLAKE3_USE_NEON == 1\n  return 4;",
         "#if BLAKE3_USE_NEON == 1\n  return 8;"),
    ):
        path = local / name
        source = path.read_text()
        if source.count(old) != 1:
            raise ValueError(f"unexpected batch selection in {name}")
        path.write_text(source.replace(old, new))
    path = local / "blake3_neon.c"
    source = path.read_text()
    helper = Path(__file__).with_name("native") / "blake3_pairs.h"
    insert = source.index("static void blake3_hash4_neon(")
    loop = source.index("  while (num_inputs >= 4) {", insert)
    source = source[:insert] + helper.read_text() + "\n" + source[insert:loop] + """  while (num_inputs >= 8) {
    blake3_hash8_neon(inputs, blocks, key, counter, increment_counter, flags,
                      flags_start, flags_end, out);
    if (increment_counter) counter += 8;
    inputs += 8;
    num_inputs -= 8;
    out += 8 * BLAKE3_OUT_LEN;
  }
""" + source[loop:]
    path.write_text(source)
    return local, LABEL
