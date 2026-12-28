#!/usr/bin/env python3
"""Checks the launcher's rustc dep-info parser (spaces, comments, target line)."""
import pathlib
import subprocess
import sys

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
print("launcher dependency tests passed")
