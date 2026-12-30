#!/usr/bin/env python3
"""Checks the launcher's rustc dep-info parser (spaces, comments, target line)."""
import os
import pathlib
import subprocess
import sys
import tempfile

awk = pathlib.Path(__file__).resolve().parents[1] / "bootstrap" / "depinfo.awk"
sample = (
    "driver: /a/main.rs /a/my\\ dir/x.vel /a/y.c\n"
    "\n"
    "/a/main.rs:\n"
    "/a/my\\ dir/x.vel:\n"
    "/a/y.c:\n"
    "/a/docs/primer.md:\n"
    "/a/natives.txt:\n"
    "/tmp/build/core.o:\n/tmp/build/symbols:\n"
    "# env-dep:HOME=/x:\n"
)
out = subprocess.run(["awk", "-f", str(awk)], input=sample, capture_output=True, text=True, check=True).stdout
want = "/a/my dir/x.vel\n/a/docs/primer.md\n/a/natives.txt\n"
if out != want:
    sys.exit(f"depinfo mismatch: {out!r} != {want!r}")
linux_out = subprocess.run(["awk", "-v", "all_inputs=1", "-f", str(awk)], input=sample,
                           capture_output=True, text=True, check=True).stdout
if linux_out.splitlines() != ["/a/main.rs", "/a/my dir/x.vel", "/a/y.c", "/a/docs/primer.md",
                              "/a/natives.txt", "/tmp/build/core.o", "/tmp/build/symbols"]:
    sys.exit(f"Linux depinfo mismatch: {linux_out!r}")
launcher = awk.parents[3] / "vela"
text = launcher.read_text()
if "vela-*/src/*.vel" in text:
    sys.exit("launcher must not glob package sources; use rustc dep-info")
# Fail before trying Rust or Clang on a checkout without initialized submodules.
with tempfile.TemporaryDirectory() as tmp:
    root = pathlib.Path(tmp)
    (root / "vela").write_text(text)
    (root / "tools").mkdir()
    (root / "tools/legacy.sh").write_bytes((launcher.parent / "tools/legacy.sh").read_bytes())
    if sys.platform == "linux":
        linux = pathlib.Path("tools/linux/selfhost.sh")
        (root / linux).parent.mkdir(parents=True)
        (root / linux).write_text((launcher.parent / linux).read_text())
        version = subprocess.run(["sh", "vela", "--version"], cwd=root,
                                 env=dict(PATH=os.environ["PATH"]), capture_output=True, text=True, check=True)
        assert version.stdout.startswith("vela ") and not (root / ".build").exists()
    for command, path in [
        ("--version", "packages/vela-http/src/http.vel"),
        *([("check", "packages/vela-sqlite/src/sqlite.c")] if sys.platform == "darwin" else []),
        ("check", "packages/vela-ui/src/ui.vel"),
        ("web", "packages/vela-web/cli.py"),
        ("tokens", "apps/vela-tokens/report.vel"),
        ("bootstrap", "apps/vela-expenses/main.vel"),
        ("bootstrap", "apps/vela-tokens/main.vel"),
        ("verify", "packages/vela-web/ci.py"),
        ("test", "apps/vela-balance/main.vel"),
    ]:
        result = subprocess.run(["sh", "vela", command], cwd=root, capture_output=True, text=True,
                                env=dict(os.environ, VELA_DRIVER="legacy"))
        if not result.returncode or path not in result.stderr or "git submodule update --init --recursive" not in result.stderr:
            sys.exit(f"missing submodule diagnostic for {path}: {result.stderr!r}")
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).touch()

    # Exercise the Darwin launcher with real Clang runtime assembly. A tiny
    # stand-in for rustc reports the embedded target and records seed builds.
    if sys.platform == "darwin" and os.uname().machine == "arm64":
        pkg = root / "packages/vela"
        (pkg / "src").mkdir(parents=True)
        (pkg / "src/core.c").write_text("int value;\n")
        (pkg / "src/scan.s").touch()
        (pkg / "bootstrap").mkdir()
        (pkg / "bootstrap/depinfo.awk").write_text(awk.read_text())
        (pkg / "bootstrap/select.sh").touch()
        stub = root / "rustc"
        stub.write_text("""#!/bin/sh
set -eu
echo build >> builds
printf 'driver: main.rs\\n%s:\\n' "$PWD/packages/vela-ui/src/ui.vel" > "$VX_RUNTIME/driver.d"
echo '#!/bin/sh' > "$VX_RUNTIME/driver"
grep build_version "$VX_RUNTIME/core.s" | sed 's/^/echo /' >> "$VX_RUNTIME/driver"
chmod +x "$VX_RUNTIME/driver"
""")
        stub.chmod(0o755)
        env = dict(os.environ, VELA_DRIVER="legacy", PATH=str(root) + os.pathsep + os.environ["PATH"])
        for target, builds in [("13.0", 1), ("13.0", 1), ("14.0", 2), ("13.0", 3)]:
            env["MACOSX_DEPLOYMENT_TARGET"] = target
            out = subprocess.check_output(["sh", "vela", "--version"], cwd=root, env=env, text=True)
            count = len((root / "builds").read_text().splitlines())
            if f"macos, {target[:2]}, 0" not in out or count != builds:
                sys.exit(f"stale target for macOS {target}, {count} builds, got {out!r}")

        # Simulate another client atomically replacing the shared driver as
        # soon as the bootstrap releases the build lock. Its later probes
        # must still compare the original seed with the original runtime.
        (pkg / "bootstrap/host.py").write_text("""
from pathlib import Path
build = Path(".build")
assert not (build / "compiler.lock").exists()
replacement = build / "replacement"
replacement.write_text("other target")
replacement.replace(build / "vela")
""")
        (pkg / "bootstrap/rebuild.py").write_text("""
import sys
from pathlib import Path
assert "macos, 13, 0" in Path(sys.argv[1]).read_text(), "bootstrap lost its seed"
""")
        subprocess.run(["sh", "vela", "bootstrap"], cwd=root, env=env, check=True)

print("launcher dependency tests passed")
