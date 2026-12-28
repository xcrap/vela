#!/usr/bin/env python3
"""Compare offline token reporters in isolated, synthetic home directories on macOS."""
import argparse
import datetime
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

APP = Path(__file__).resolve().parents[1]
ROOT = APP.parents[1]
TOOL = Path.home() / ".bun/install/cache/@tokscale/cli-darwin-arm64@4.27.2@@@1/bin/tokscale"
NAMES = ("vela", "tokscale")
PHASES = ("cold", "warm")
FIELDS = ("input", "output", "cacheRead", "cacheWrite")
RATES = dict(zip(FIELDS, (2, 4, 1, 3)))  # synthetic microdollars per token
ROUNDS = 12


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in records),
                    encoding="utf-8")


def fixture(root):
    # The reference uses disjoint, per-event quantities. Codex files instead
    # contain cumulative counters and input that includes cache reads.
    expected = {}
    for client in ("claude", "codex"):
        model = "vela-demo-" + client
        row = dict.fromkeys(FIELDS, 0)
        row.update(model=model, messageCount=0, micros=0)
        expected[client] = row
        for file in range(8):
            session = f"00000000-0000-4000-8000-{file + 1:012d}"
            start = datetime.datetime(2026, 3, 1, 10, file * 3)
            stamp = start.isoformat() + "Z"
            logs = []
            if client == "codex":
                logs = [dict(timestamp=stamp, type="session_meta", payload=dict(
                            id=session, timestamp=stamp, model=model)),
                        dict(timestamp=stamp, type="turn_context", payload=dict(model=model))]
                cumulative = {}
            for index in range(64):
                stamp = (start + datetime.timedelta(seconds=index + 1)).isoformat() + "Z"
                token = dict(input=133 + (file * 13 + index) % 101, output=71 + index % 59,
                             cacheRead=510 + index, cacheWrite=7 + file if client == "claude" else 0)
                for key in FIELDS:
                    row[key] += token[key]
                    row["micros"] += token[key] * RATES[key]
                row["messageCount"] += 1
                if client == "claude":
                    usage = dict(input_tokens=token["input"], output_tokens=token["output"],
                                 cache_read_input_tokens=token["cacheRead"],
                                 cache_creation_input_tokens=token["cacheWrite"])
                    logs.append(dict(timestamp=stamp, type="assistant", sessionId=session,
                                     requestId=f"req-{file}-{index}", message=dict(
                                         id=f"msg-{file}-{index}", role="assistant", model=model,
                                         content=[dict(type="text", text="demo")], usage=usage)))
                else:
                    delta = dict(input_tokens=token["input"] + token["cacheRead"],
                                 cached_input_tokens=token["cacheRead"], output_tokens=token["output"],
                                 reasoning_output_tokens=0, total_tokens=sum(token.values()))
                    cumulative = {k: v + cumulative.get(k, 0) for k, v in delta.items()}
                    info = dict(last_token_usage=delta, total_token_usage=cumulative)
                    logs.append(dict(timestamp=stamp, type="event_msg",
                                     payload=dict(type="token_count", info=info)))
            if client == "claude":
                path = root / ".claude/projects/demo" / (session + ".jsonl")
            else:
                path = root / ".codex/sessions/2026/03/01" / f"rollout-{start.isoformat().replace(':', '-')}-{session}.jsonl"
            write(path, logs)

    # Same synthetic rates, supplied in each reporter's native format.
    rates = dict(input_cost_per_million_tokens=RATES["input"],
                 output_cost_per_million_tokens=RATES["output"],
                 cache_read_input_token_cost_per_million_tokens=RATES["cacheRead"],
                 cache_creation_input_token_cost_per_million_tokens=RATES["cacheWrite"])
    per_token = {k.replace("_per_million_tokens", "_per_token") if k.startswith(("input_", "output_"))
                 else k.removesuffix("_per_million_tokens"): v / 1e6 for k, v in rates.items()}
    models = [row["model"] for row in expected.values()]
    settings = root / ".config/tokscale"
    write(settings / "custom-pricing.json", [{"models": dict.fromkeys(models, rates)}])
    write(settings / "cache/pricing-litellm.json", [{"data": dict.fromkeys(models, per_token)}])
    return expected


def micros(value):
    return int((Decimal(value) * 1_000_000).quantize(1, rounding=ROUND_HALF_UP))


def validate(name, output, expected):
    doc = json.loads(output, parse_float=Decimal)
    if len(doc["entries"]) != len(expected):
        raise ValueError(f"{name} returned a different number of rows")
    observed = {}
    for row in doc["entries"]:
        item = {key: row[key] for key in (*FIELDS, "model", "messageCount")}
        item["micros"] = micros(row["cost"])
        observed[row["client"]] = item
    if observed != expected:
        raise ValueError(f"{name} returned unexpected model totals: {observed}")
    total = sum(row[field] for row in expected.values() for field in FIELDS)
    messages = sum(row["messageCount"] for row in expected.values())
    cost = sum(row["micros"] for row in expected.values())
    if name == "tokscale":
        totals = (sum(doc["total" + key[0].upper() + key[1:]] for key in FIELDS),
                  doc["totalMessages"], micros(doc["totalCost"]))
    else:
        totals = (doc["totalTokens"], doc["messageCount"], micros(doc["cost"]))
        if doc["unpriced"] or doc["unreadableFiles"]:
            raise ValueError("Vela returned an incomplete report")
    if totals != (total, messages, cost):
        raise ValueError(f"{name} returned unexpected aggregate totals: {totals}")


def invoke(name, home, expected):
    env = dict(HOME=str(home), TMPDIR=str(home / "tmp"), XDG_CACHE_HOME=str(home / ".cache"),
               XDG_CONFIG_HOME=str(home / ".config"), PATH="/usr/bin:/bin", TZ="UTC", TOKSCALE_OFFLINE="1")
    cmd = [Path.cwd() / name, "models", "--home", home, "--json", "--offline"]
    with tempfile.TemporaryFile(dir=home.parent) as out, tempfile.TemporaryFile(dir=home.parent) as err:
        start = time.perf_counter_ns()
        with subprocess.Popen(cmd, cwd=home, env=env, stdout=out, stderr=err) as child:
            _, status, usage = os.wait4(child.pid, 0)
            wall_ns = time.perf_counter_ns() - start
            child.returncode = os.waitstatus_to_exitcode(status)
        if child.returncode:
            err.seek(0)
            raise RuntimeError(f"{name}: {err.read().decode(errors='replace')}")
        out.seek(0)
        validate(name, out.read(), expected)
    files = home.glob(".config/tokscale/cache/source-message-cache-v2/**/*.bin")
    return dict(wall_ns=wall_ns, cpu_ns=round((usage.ru_utime + usage.ru_stime) * 1e9),
                peak_rss_bytes=usage.ru_maxrss, cache_bytes=sum(p.stat().st_size for p in files))


def worker(rounds):
    # The entire worker runs inside a sandbox. Startup measurements include the
    # reporter processes but exclude sandbox setup and checking their JSON.
    template = Path.cwd() / "data"
    (template / "tmp").mkdir(parents=True)
    expected = fixture(template)
    sizes = {name: Path(name).stat().st_size for name in NAMES}
    files = {str(p.relative_to(template)): sha(p) for p in sorted(template.rglob("*")) if p.is_file()}
    versions = {name: subprocess.check_output(
        [str(Path(name).resolve()), "--version"], text=True).strip() for name in ("tokscale",)}
    samples = []
    for index in range(-1, rounds):
        order = NAMES if index % 2 == 0 else NAMES[::-1]
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as temp:
            homes = {name: shutil.copytree(template, Path(temp) / str(i)) for i, name in enumerate(order)}
            result = {"round": index, "order": order}
            for phase in PHASES:
                result[phase] = {name: invoke(name, homes[name], expected) for name in order}
                if result[phase]["tokscale"]["cache_bytes"] == 0:
                    raise ValueError("Tokscale did not create its expected local message cache")
            for home in homes.values():
                if any(sha(home / path) != digest for path, digest in files.items()):
                    raise ValueError("A reporter modified a synthetic input")
            if index >= 0:
                samples.append(result)
    print(json.dumps(dict(samples=samples, expected=expected, fixture_sha256=files,
                          binary_bytes=sizes, versions=versions)))


def execute(check, tokscale):
    with tempfile.TemporaryDirectory(prefix="vela-tokens-") as directory:
        root = Path(directory).resolve()
        source = APP / "report.vel"
        subprocess.run([ROOT / "vela", "build", source, "-o", root / "vela"], check=True,
                       stdout=subprocess.DEVNULL)
        shutil.copyfile(tokscale, root / "tokscale")
        (root / "tokscale").chmod(0o755)
        shutil.copyfile(__file__, root / "compare.py")
        home = root / "home"
        home.mkdir()
        # Copy only the installed executable. Neither reporter can read the
        # user's actual session files or contact a remote pricing service.
        policy = ('(version 1)(allow default)(deny network*)'
                  f'(deny file-read* file-write* (subpath {json.dumps(str(Path.home().resolve()))}))')
        command = ["/usr/bin/sandbox-exec", "-p", policy, sys.executable, "-IB", "-c",
                   "import runpy,sys; runpy.run_path('compare.py')['worker'](int(sys.argv[1]))",
                   "0" if check else str(ROUNDS)]
        output = subprocess.check_output(command, cwd=root, env=dict(
            HOME=str(home), TMPDIR=str(root), PATH="/usr/bin:/bin", TZ="UTC", TOKSCALE_OFFLINE="1"),
            timeout=240)
        report = json.loads(output)
        report["binary_sha256"] = {name: sha(root / name) for name in NAMES}
        report["versions"]["vela"] = subprocess.check_output([ROOT / "vela", "--version"], text=True).strip()
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tokscale", type=Path, default=TOOL, help="installed native Tokscale executable")
    parser.add_argument("--check", action="store_true", help="validate only, without collecting a timing series")
    parser.add_argument("--json", type=Path, help="write the complete result")
    args = parser.parse_args()
    report = execute(args.check, args.tokscale)
    report.update(time_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                  os=platform.platform(), cpu=subprocess.check_output(
                      ["sysctl", "-n", "machdep.cpu.brand_string"], text=True).strip(),
                  rates_usd_per_million=RATES, rounds=len(report["samples"]),
                  flags=["models", "--home", "<synthetic>", "--json", "--offline"],
                  scope="Synthetic Claude and Codex files. Fresh and reused application caches.")
    # The sandbox worker only receives this script. Resolve repository paths in the parent.
    sys.path.insert(0, str(APP.parent))
    from bench import package_sources
    sources = [Path(__file__).resolve(), ROOT / "vela", *APP.glob("*.vel"), *package_sources()]
    report["source_sha256"] = {str(p.relative_to(ROOT)): sha(p) for p in sorted(sources)}
    rows = report["expected"].values()
    total = sum(row[k] for row in rows for k in FIELDS)
    amount = sum(row["micros"] for row in rows)
    print(f"Both offline reporters verified {total:,} tokens and USD {amount / 1e6:.6f} with fresh and reused caches.")
    if not args.check:
        report["medians"] = {}
        for phase in PHASES:
            report["medians"][phase] = {}
            for name in NAMES:
                med = {k: statistics.median(s[phase][name][k] for s in report["samples"])
                       for k in ("cpu_ns", "wall_ns", "peak_rss_bytes", "cache_bytes")}
                report["medians"][phase][name] = med
                print(f"{phase:<5} {name:<9} CPU {med['cpu_ns']/1e6:8.3f} ms  "
                      f"wall {med['wall_ns']/1e6:8.3f} ms  RSS {med['peak_rss_bytes']/2**20:.2f} MiB")
    if args.json:
        args.json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, ValueError, TypeError, subprocess.SubprocessError) as error:
        sys.exit(f"Token comparison failed: {error}")
