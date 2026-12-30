"""Verify the paired reports and calculate medians from every retained sample."""
import hashlib
import json
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
GOLDEN = HERE.parents[2] / "upstream/full/sums.tsv"


def require(condition, label):
    if not condition:
        raise ValueError(label)


def paired(case):
    samples = case["cpu_ns"]
    require(samples and len(samples) % 2 == 0, "missing or unbalanced samples")
    require(all(len(s) == 2 and all(type(t) is int and t > 0 for t in s) for s in samples),
            "invalid CPU readings")
    first, second = [median(column) / 1e6 for column in zip(*samples)]
    ratio = median(y / x for x, y in samples)
    faster = sum(y < x for x, y in samples)
    ties = sum(y == x for x, y in samples)
    return f"{ratio:.4f} | {first:.3f} | {second:.3f} | {faster}/{len(samples)} | {ties}"


def main():
    answers = dict(line.split() for line in GOLDEN.read_text().splitlines() if not line.startswith("#"))
    golden = hashlib.sha256(GOLDEN.read_bytes()).hexdigest()
    builds = json.loads((HERE / "builds.json").read_text())["builds"]
    binaries = {(b["revision"], name): sha for b in builds.values()
                for name, sha in b["sha256"].items()}
    fixtures = {}
    print("# Paired process CPU results")
    for folder in sorted((HERE / "raw").iterdir()):
        print(f"\n## {folder.name}\n")
        print("| Report | Workload | Paired ratio | Before ms | After ms | Faster pairs | Ties |")
        print("| --- | --- | ---: | ---: | ---: | ---: | ---: |")
        for path in sorted(folder.glob("*.json")):
            data = json.loads(path.read_text())
            require(len(data["revisions"]) == 2 and data["cpus"] and "alternate" in data["order"], path)
            if "cases" in data:
                cases = data["cases"]
                for case in cases.values():
                    require(len(case["cpu_ns"]) == data["pairs"], path)
            else:
                cases = {}
                for name, rows in data["cpu_ns"].items():
                    if name == "scan":
                        source, output = data["input_sha256"], data["output"]
                    else:
                        source, output = data["golden"], data["checksums"][name]
                        require(source == golden and output == answers[name], path)
                    cases[name] = dict(input_sha256=source, output=output, cpu_ns=rows,
                                       binary_sha256=data["builds"])
            for name, case in cases.items():
                source = case["input_sha256"], case["output"]
                require(fixtures.setdefault(name, source) == source, path)
                require(len(case["binary_sha256"]) == 2, path)
                for revision, sha in zip(data["revisions"], case["binary_sha256"]):
                    subject = "tokens" if name.startswith("tokens-") else "vx"
                    key = (revision, "scan" if name == "scan" else subject)
                    require(len(sha) == 64 and binaries.get(key) == sha, path)
                link = path.relative_to(HERE)
                print(f"| [{path.stem}]({link}) | `{name}` | {paired(case)} |")


if __name__ == "__main__":
    main()
