"""Check the position ABI, then real diagnostic carets and module maps."""
import json
from pathlib import Path
import subprocess

SOURCE = Path(__file__).resolve().parents[1] / "src/position.rs"


def check(folder, obj, seed, rebuilt=None):
    test = folder / "position-tests"
    subprocess.run(["rustc", "--edition=2021", "--test", "--cfg", "vela_bootstrap",
                    SOURCE, "-C", f"link-arg={obj}", "-o", test], check=True)
    subprocess.run([test, "--nocapture"], check=True)
    if rebuilt is None:
        return
    main = folder / "main.vel"
    imported = folder / "isle.vel"
    main.write_bytes(b"import isle\r\nfn main() { isle.wave() }")

    def compare(command, success):
        for flags in ([], ["--json"]):
            rows = [subprocess.run([driver, command, main, *flags], capture_output=True)
                    for driver in (seed, rebuilt)]
            ref, actual = rows
            if (ref.returncode != int(not success) or actual.returncode != ref.returncode
                    or ref.stdout != actual.stdout or ref.stderr != actual.stderr):
                raise ValueError(f"{command} location mismatch: {ref!r} / {actual!r}")
            if flags and json.loads(actual.stdout)["ok"] != success:
                raise ValueError(f"unexpected {command} result")

    for bad in ('fn wave() { label = "🌊a\u0301" @ }', 'fn wave() {\r\n\t@ }',
                'fn wave() {\r\n// ⚓\r\n', 'fn wave() {\r\t🌊 }'):
        imported.write_bytes(("// São\r\n" + bad).encode())
        compare("check", False)
    imported.write_bytes('// São\r\nfn wave() {}\rfn tide() {}\nstruct Sky { x: u64 }'.encode())
    compare("map", True)
    compare("brief", True)

    # A relative file can share the displayed name of the bundled module.
    # Check against source positions, since the seed also uses this index.
    (folder / "@std").mkdir()
    (folder / "@std/net.vel").write_text("import net\nfn main() {}\n")
    for driver in (seed, rebuilt):
        data = subprocess.check_output([Path(driver).resolve(), "map", "@std/net.vel", "--json"],
                                       cwd=folder)
        symbols = {s["name"]: (s["line"], s["column"]) for s in json.loads(data)["symbols"]}
        if symbols["main"] != (2, 4) or symbols["net.done"] != (2, 4):
            raise ValueError(f"source positions leaked between modules: {symbols}")
