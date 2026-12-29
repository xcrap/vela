#!/usr/bin/env python3
"""Checks the launcher's rustc dep-info parser (spaces, comments, target line)."""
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
launcher = awk.parents[3] / "vela"
text = launcher.read_text()
if "vela-*/src/*.vel" in text:
    sys.exit("launcher must not glob package sources; use rustc dep-info")
# Fail before trying Rust or Clang on a checkout without initialized submodules.
with tempfile.TemporaryDirectory() as tmp:
    root = pathlib.Path(tmp)
    (root / "vela").write_text(text)
    for command, path in [
        ("--version", "packages/vela-http/src/http.vel"),
        ("check", "packages/vela-sqlite/src/sqlite.c"),
        ("check", "packages/vela-ui/src/ui.vel"),
        ("web", "packages/vela-web/cli.py"),
        ("tokens", "apps/vela-tokens/report.vel"),
        ("bootstrap", "apps/vela-expenses/main.vel"),
        ("bootstrap", "apps/vela-tokens/main.vel"),
        ("verify", "packages/vela-web/ci.py"),
        ("test", "apps/vela-balance/main.vel"),
    ]:
        result = subprocess.run(["sh", "vela", command], cwd=root, capture_output=True, text=True)
        if not result.returncode or path not in result.stderr or "git submodule update --init --recursive" not in result.stderr:
            sys.exit(f"missing submodule diagnostic for {path}: {result.stderr!r}")
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).touch()
print("launcher dependency tests passed")
