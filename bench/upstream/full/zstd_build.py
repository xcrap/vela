"""Build the single-threaded Zstandard providers described in zstd.md."""
from hashlib import sha256
from pathlib import Path
import platform
import subprocess

VERSION = "2.2.1+zstd.1.6.0"
DIGEST = "b4a3b8e53860f4b1da2752f7cc4dc6fb84ed681b38d7cebbe1b4149a2c4ed200"
X86_DIGEST = "efb535431c893ec38a2ba3d5f014202d3bf25f03b810aa0e7a91d492492f1141"
X86_LABEL = "1.6.0 (zstd-sys, x86-64 prefetch decoder with assembly)"
FLAGS = ["-DNDEBUG", "-DZSTD_LEGACY_SUPPORT=0", "-DXXH_NAMESPACE=ZSTD_"]
LABEL = "1.6.0 (zstd-sys, Vela ARM64 packed sequences, 32-byte literals)"


def inputs(root, x86=False):
    paths = [*root.glob("*.h"), *(root / "common").glob("*.[ch]"),
             *(root / "decompress").glob("*.[ch]")]
    if x86:
        paths.extend((root / "decompress").glob("*.S"))
    return {p.relative_to(root): p.read_bytes() for p in sorted(paths)}


def digest(files):
    h = sha256()
    for path, data in files.items():
        h.update(path.as_posix().encode() + b"\0" + sha256(data).digest())
    return h.hexdigest()


def sequence_reads(body):
    """Use one register per sequence symbol and omit empty length fields."""
    # A sequence symbol is a packed 8-byte record. Without the register
    # constraint Clang splits each safe memcpy into several smaller loads.
    start = body.index("#  if defined(__GNUC__) && !defined(__clang__)\n    ZSTD_seqSymbol llDInfoS")
    end = body.index("    (void)longOffsets;", start)
    reads = ["    ZSTD_STATIC_ASSERT(sizeof(ZSTD_seqSymbol) == sizeof(U64));"]
    for field, state in (("ll", "LL"), ("ml", "ML"), ("of", "Offb")):
        reads.append(f"""    U64 {field}Word = MEM_read64(seqState->state{state}.table + seqState->state{state}.state);
    __asm__ ("" : "+r" ({field}Word));
    ZSTD_seqSymbol {field}DInfoS;
    ZSTD_seqSymbol* const {field}DInfo = &{field}DInfoS;
    ZSTD_memcpy({field}DInfo, &{field}Word, sizeof({field}Word));""")
    body = body[:start] + "\n".join(reads) + "\n" + body[end:]

    # FSE state transitions need at most nine bits. Compute the mask in a
    # register, preserving the zero-width case and BIT_getMiddleBits shift.
    body = body.replace("size_t const lowBits = BIT_readBits(bitD, nbBits);", """
    ZSTD_STATIC_ASSERT(LLFSELog < 32 && MLFSELog < 32 && OffFSELog < 32);
    U32 const shift = (64 - bitD->bitsConsumed - nbBits) & 63;
    size_t const lowBits = (bitD->bitContainer >> shift) & (((U32)1 << nbBits) - 1);
    BIT_skipBits(bitD, nbBits);""", 1)

    # A wide offset may require a reload even when both length codes are
    # complete. With zero extra length bits, totalBits is just ofBits.
    # Keep the full sum for the actual reload after reading match bits.
    start = body.index("        if (mlBits > 0)", start)
    end = body.index("        DEBUGLOG(6,", start)
    lengths = """        ZSTD_STATIC_ASSERT(16+LLFSELog+MLFSELog+OffFSELog < STREAM_ACCUMULATOR_MIN_64);
        if (UNLIKELY((mlBits | llBits) != 0 ||
                     ofBits >= STREAM_ACCUMULATOR_MIN_64-(LLFSELog+MLFSELog+OffFSELog))) {
            seq.matchLength += BIT_readBits(&seqState->DStream, mlBits);
            if (UNLIKELY(totalBits >= STREAM_ACCUMULATOR_MIN_64-(LLFSELog+MLFSELog+OffFSELog)))
                BIT_reloadDStream(&seqState->DStream);
            seq.litLength += BIT_readBits(&seqState->DStream, llBits);
        }

"""
    return body[:start] + lengths + body[end:]


def literal_copy(body):
    """Use the 32 bytes of padding guaranteed by both checked fast paths."""
    for name in ("ZSTD_execSequence", "ZSTD_execSequenceSplitLitBuffer"):
        start = body.index("    /* Copy Literals:", body.index("size_t " + name + "("))
        end = body.index("    op = oLitEnd;", start)
        # Normal in-place output stops before the literal buffer. On the
        # split path, op + litLen + matchLen <= litPtr + litLen - 32.
        # Both leave the first 32-byte source and destination disjoint.
        body = body[:start] + """    /* Both literal buffers and the output have 32 bytes of padding. */
    ZSTD_STATIC_ASSERT(WILDCOPY_OVERLENGTH >= 32);
    ZSTD_memcpy(op, *litPtr, 32);
    if (UNLIKELY(sequence.litLength > 32))
        ZSTD_wildcopy(op + 32, (*litPtr) + 32, sequence.litLength - 32, ZSTD_no_overlap);
""" + body[end:]
    return body


def tune(body):
    """Modify only a private copy of the exact pinned 1.6.0 source."""
    body = literal_copy(sequence_reads(body))
    body = body.replace("    PREFETCH_L1(match);", "", 1)

    # Both execution paths have already checked the padded output bound
    # and selected a match in the current prefix. A distance of at least
    # 32 keeps source and destination disjoint throughout the first copy.
    # No extra bytes are read at the end of the literal input.
    normal = "if (LIKELY(sequence.offset >= WILDCOPY_VECLEN)) {"
    fast = """if (LIKELY(sequence.offset >= 32)) {
        ZSTD_STATIC_ASSERT(WILDCOPY_OVERLENGTH >= 32);
        ZSTD_memcpy(op, match, 32);
        if (sequence.matchLength > 32)
            ZSTD_wildcopy(op + 32, match + 32, sequence.matchLength - 32, ZSTD_no_overlap);
        return sequenceLength;
    }
    """
    return body.replace(normal, fast + normal)


def prepare(metadata, folder, zstd, cpu):
    """Return include directory, linker inputs and provider identity."""
    system = zstd / "include", ["-L", zstd / "lib", "-lzstd"], zstd.resolve().name
    x86 = platform.system() == "Linux" and platform.machine() == "x86_64"
    if not x86 and (platform.system() != "Darwin" or platform.machine() != "arm64"):
        return system
    crate = next((p for p in metadata["packages"]
                  if p["name"] == "zstd-sys" and p["version"] == VERSION), None)
    if crate is None:
        return system
    root = Path(crate["manifest_path"]).parent / "zstd" / "lib"
    files = inputs(root, x86)
    if digest(files) != (X86_DIGEST if x86 else DIGEST):
        return system

    local = folder / "zstd-provider"
    local.mkdir()
    objects = []
    for path, data in files.items():
        target = local / path
        target.parent.mkdir(exist_ok=True)
        if not x86 and path.name == "zstd_decompress_block.c":
            data = tune(data.decode()).encode()
        target.write_bytes(data)
    # The Linux worker uses the unchanged decoder and Huffman assembly
    # from the locked crate. Keep the sequence edits specific to ARM64.
    compiler = "cc" if x86 else "clang"
    flags = [*FLAGS, "-fPIC" if x86 else "-DZSTD_DISABLE_ASM"]
    for path in files:
        if path.suffix in (".c", ".S"):
            obj = folder / ("provider_" + path.stem + ".o")
            # Keep hot sequence loop boundaries stable when the other
            # linked objects change size.
            block = []
            if path.name == "zstd_decompress_block.c":
                block.append("-falign-loops=32")
                if x86:
                    # Use the upstream pipelined decoder. It prefetches
                    # match data while earlier sequences are being copied.
                    block.append("-DZSTD_FORCE_DECOMPRESS_SEQUENCES_LONG")
            subprocess.run([compiler, *cpu, *flags, *block, "-I", local / "common",
                            "-c", local / path, "-o", obj], check=True)
            objects.append(obj)
    return local, objects, X86_LABEL if x86 else LABEL
