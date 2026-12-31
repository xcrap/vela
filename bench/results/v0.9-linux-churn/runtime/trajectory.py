"""Compare every N-body state word before and after the standalone optimizer."""
import hashlib
from pathlib import Path
import platform
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[4]
TOOLS = ROOT / ".build/x86_64"
STEPS = (0, 1, 2, 11, 101, 8192, 2_000_000)
EXPECTED = "cc6945e6b238a42538cb548e20f86a8d3800b06f65f9e0bde1884a84d9247fa8"


def program():
    source = (ROOT / "bench/upstream/full/vela/numerics.vel").read_text()
    functions = source[source.index("fn init("):source.index("fn nbody(")]
    calls = "".join(f"    snapshotAt({n})\n" for n in STEPS)
    return functions + """fn snapshotAt(steps: u64) {
    bodies = array(35)
    init(mut bodies)
    advance(mut bodies, steps)
    print(floatBits(energy(bodies)))
    for i in 0..35 { print(bodies[i]) }
}
fn main() {
""" + calls + "}\n"


def compare(folder):
    source, kernel = folder / "state.vel", folder / "runtime.s"
    raw, final = folder / "raw.s", folder / "final.s"
    source.write_text(program())
    kernel.write_bytes(subprocess.check_output(["sh", ROOT / "packages/vela/bootstrap/core/runtime.sh"]))
    raw.write_bytes(subprocess.check_output([TOOLS / "vela-core", "--native", source]))
    final.write_bytes(subprocess.check_output([TOOLS / "vela-optimize", raw]))
    if "cbnz x3, .Lfixed" not in final.read_text():
        raise ValueError("the counted row loop was not generated")
    outputs = []
    for listing in (raw, final):
        exe = listing.with_suffix("")
        subprocess.run([TOOLS / "vela-core-link", listing, "-o", exe, "--kernel", kernel], check=True)
        exe.chmod(0o700)
        outputs.append(subprocess.check_output([exe], timeout=60))
    for index, (old, new) in enumerate(zip(*(out.splitlines() for out in outputs), strict=True)):
        if old != new:
            step, field = divmod(index, 36)
            label = "energy" if not field else f"body word {field - 1}"
            raise ValueError(f"{STEPS[step]} steps, {label} differs: {old!r} vs {new!r}")
    if outputs[0] != outputs[1] or hashlib.sha256(outputs[0]).hexdigest() != EXPECTED:
        raise ValueError("state differs from the archived run")
    print(f"Matched {len(STEPS) * 36} state words through {STEPS[-1]:,} steps. SHA-256 {EXPECTED}")


if __name__ == "__main__":
    if (platform.system(), platform.machine()) != ("Linux", "x86_64"):
        raise SystemExit("use the Linux x86-64 checkout for this comparison")
    with tempfile.TemporaryDirectory() as work:
        compare(Path(work))
