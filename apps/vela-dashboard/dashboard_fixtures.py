"""Small synthetic inputs shared by dashboard and native UI tests.

Build these in each test's temporary directory. They are never benchmark results.
"""

APP_GROUPS = {
    "apps": ("textstat", "ledger", "manifest", "balance", "tokens", "expenses"),
    "http": ("http",),
    "tcp": ("tcp",),
    "fanout": ("fanout",),
    "structured": ("http-patch",),
}


def sample(name, languages):
    return {
        "cpu_ns": {lang: {"median": 100000 * (i + 1)} for i, lang in enumerate(languages)},
        "vs": {lang: {"verdict": "win"} for lang in languages[1:]},
        "preflight_cases": 3,
        "input_sha256": "fixture-" + name,
        "input_bytes": 64,
        "output": name + "\n",
    }


def kernel():
    return {
        "time_utc": "2000-01-01T00:00:00+00:00",
        "environment": {
            "cpu": "test CPU", "architecture": "arm64", "os": "macOS 1.0", "clang": "fixture clang",
            "vela": "fixture Vela", "blood": "fixture Blood", "rust": "fixture Rust",
            "source_sha256": {"fixture": "source"}, "vela_assembly_sha256": "assembly",
        },
        "primary_clock": "cpu_ns", "rounds": 24, "preflight_cases": 9,
        "minimum_fraction": 0.03, "per_comparison_alpha": 0.05 / 6,
        "cases": {name: sample(name, ("vela", "blood", "rust")) for name in ("fib", "heap", "counts")},
    }


def apps(kind, repeat=False):
    report = kernel()
    del report["preflight_cases"]
    report["primary_clock"] = "child_user_plus_system_cpu_ns"
    if repeat:
        report["time_utc"] = "2000-01-01T01:00:00+00:00"
    group = APP_GROUPS[kind]
    report["cases"] = {name: sample(name, ("vela", "blood", "rust", "c", "php")) for name in group}
    if kind == "structured":
        report["cases"]["http-patch"].update(request_method="PATCH", request_bytes=12, request_sha256="patch")
    if kind in ("tcp", "fanout"):
        streams = 4 if kind == "fanout" else 1
        report["cases"][kind].update(streams=streams, bytes_per_stream=64, input_bytes=64 * streams)
    return report
