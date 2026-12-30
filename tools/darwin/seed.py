"""Create or verify the Mac compiler listing with a reproduced Linux Vela compiler."""
import argparse
import gzip
import hashlib
import io
from pathlib import Path
import sys

from bootstrap import SEED, compile_with, seed

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("compiler", type=Path)
parser.add_argument("--write", action="store_true", help="replace the reviewed Darwin seed")
args = parser.parse_args()
source = compile_with(args.compiler.resolve(), "vela-core")
if args.write:
    SEED.mkdir(parents=True, exist_ok=True)
    archive = SEED / "vela-core.s.gz"
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", fileobj=buf, mode="wb", mtime=0) as writer:
        writer.write(source)
    archive.write_bytes(buf.getvalue())
    (SEED / "SHA256SUMS").write_text(hashlib.sha256(buf.getvalue()).hexdigest() + "  " + archive.name + "\n")
if source != seed():
    sys.exit("Vela compiler did not reproduce the pinned Darwin assembly")
print("Darwin assembly reproduced", len(source), "bytes")
