"""Publish entry-file edits proposed by Vela, only after an independent recheck."""
import difflib
import fcntl
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
HOST = ROOT / "packages/vela/bootstrap/core/hosted.sh"


def snapshot(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("expected a regular .vel file without links")
    if info.st_size > 2097152:
        raise ValueError("entry exceeds 2 MiB")
    return info.st_dev, info.st_ino, info.st_mode, info.st_mtime_ns, info.st_ctime_ns


def fix(path, write):
    shown = path
    path = path.parent.resolve(strict=True) / path.name
    before = snapshot(path)
    if write and (not os.access(path, os.W_OK) or before[2] & 0o7000):
        raise ValueError("cannot safely replace file")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as source:
        fcntl.flock(source, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if before != snapshot(path):
            raise ValueError("source changed")
        original = source.read(2097153)
        with tempfile.TemporaryDirectory() as work:
            proposal = Path(work).resolve() / "change.vel"
            proc = subprocess.run(["sh", HOST, "propose", path, proposal],
                                  env=dict(os.environ, VELA_DRIVER="reference"), stdout=subprocess.PIPE)
            if proc.returncode == 0:
                name = "".join(c if c.isprintable() else "?" for c in str(shown))
                print(f"OK  {name}  (nothing to fix)")
                return
            report = json.loads(proc.stdout)
            if (proc.returncode != 1 or not proposal.is_file()
                    or report.get("ok") is not False):
                raise ValueError("No exact fixes")
            revised = proposal.read_bytes()
        if original == revised or len(revised) > 2097152:
            raise ValueError("no valid change")
        # Use the same import root as the entry. A failed check must leave
        # the user's source and permissions untouched.
        fd, name = tempfile.mkstemp(dir=path.parent, suffix=".vel", prefix="vela_fix_")
        temp = Path(name)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(revised)
                stream.flush()
                if write:
                    os.fchmod(stream.fileno(), before[2] & 0o777)
            candidate = snapshot(temp)
            check = subprocess.run(["sh", HOST, "check", temp, "--json"],
                                   env=dict(os.environ, VELA_INCREMENTAL="0", VELA_DRIVER="reference"),
                                   stdout=subprocess.PIPE)
            checked = json.loads(check.stdout)
            # Preserve exact fixes beside unresolved names. Anything new,
            # ambiguous or missing from the recheck stops publication.
            remaining = checked.get("diagnostics", [])
            if check.returncode or not checked.get("ok"):
                old = [d for d in report["diagnostics"] if "fix" not in d]
                if (check.returncode != 1 or not remaining or checked.get("omitted")
                        or len(old) != len(remaining) or any(
                            d.get("code") != "unknown_name" or "fix" in d
                            or d["message"] != prior["message"] or d["code"] != prior["code"]
                            or Path(d["file"]) != temp or Path(prior["file"]) != path
                            for d, prior in zip(remaining, old))):
                    raise ValueError("proposed changes do not pass the checker")
            lines = difflib.unified_diff(
                original.decode().splitlines(True), revised.decode().splitlines(True),
                fromfile=str(shown), tofile=str(shown))
            patch = "".join(line if line.endswith("\n") else
                            line + "\n\\ No newline at end of file\n" for line in lines)
            if write:
                if before != snapshot(path) or candidate != snapshot(temp):
                    raise ValueError("source or edit changed during check")
                os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
    if sys.stdout.isatty():
        patch = "".join(c if c in "\n\t" or c.isprintable() else "?" for c in patch)
    sys.stdout.write(patch)
    if remaining:
        for error in remaining:
            message = "".join(c if c.isprintable() else "?" for c in error["message"])
            print(f"{error['line']}:{error['column']} [unknown_name] {message}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    args = sys.argv[1:]
    write = "--write" in args
    if write:
        args.remove("--write")
    if len(args) == 1 and Path(args[0]).suffix != ".vel":
        sys.exit("vela fix changes only .vel files")
    if len(args) != 1 or args[0].startswith("-"):
        sys.exit("usage: vela fix FILE.vel [--write]")
    try:
        fix(Path(args[0]), write)
    except (OSError, ValueError) as error:
        sys.exit(f"vela fix: {error}. Nothing was changed")
