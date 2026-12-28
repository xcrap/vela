"""Cross-check every decimal byte and every partial ARM64 data row."""
import ctypes as c
import subprocess
import sys


def check(folder, assembly):
    linux = sys.platform == "linux"
    lib = folder / "data.dylib"
    flags = ["-shared", "-Wl,-z,noexecstack"] if linux else ["-dynamiclib"]
    subprocess.run(["cc", *flags, assembly, "-o", lib], check=True)
    name = "vx_user.vela_arm_data" if linux else "vela_arm_data"
    emit = getattr(c.CDLL(str(lib)), name)
    emit.argtypes = c.c_char_p, c.c_size_t, c.c_void_p, c.c_size_t
    emit.restype = c.c_size_t
    empty = b"\xfd" * (848 + 16)
    buf = c.create_string_buffer(empty, len(empty))
    out = c.byref(buf, 8)
    cases = [bytes([b]) for b in range(256)]
    for size in range(193):
        cases.extend([bytes(range(size)), b"\xff" * size])
    for src in cases:
        size = len(src)
        capacity = 10 * ((size + 23) // 24) + 4 * size
        expected = b"".join(("    .byte " + ",".join(map(str, src[i:i+24])) + "\n").encode()
                            for i in range(0, size, 24))
        buf.raw = empty
        if capacity and (emit(src, size, out, capacity - 1) or buf.raw != empty):
            raise ValueError(f"short buffer accepted at length {size}")
        used = emit(src, size, out, capacity)
        if used != len(expected) or buf.raw != empty[:8] + expected + empty[8 + used:]:
            raise ValueError(f"data emission mismatch at length {size}")
    buf.raw = empty
    if emit(bytes(193), 193, out, 848) or buf.raw != empty:
        raise ValueError("oversized data batch accepted")
    print(f"ARM64 byte directives matched {len(cases)} cases and rejected short buffers")
