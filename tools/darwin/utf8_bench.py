"""Time UTF-8 validation before and after utf8.s and print JSON.

Run it alone on an idle machine. Rust's standard library is a reference point
when rustc is installed. Without it those rows are missing.
"""
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

import utf8_probe

SIZE = 1 << 24
TEXT = {
    "ascii": "The ferry leaves Horta at nine and reaches Madalena half an hour later. ",
    "portuguese": "Não há ligação à ilha amanhã, porque o mar está bravo. Só saímos na terça, "
                  "depois das três, se a previsão não mudar até lá. ",
    "cjk": "東京から京都まで新幹線で二時間ほどかかります。朝早く出発すれば昼前に着きます。",
    "emoji": "🚢👍🏽🌋🐋⛵️🎉🚲🌊",
    "mostly_ascii": "The quick look at this log line shows nothing odd at all, " * 12 + "café. ",
}


def corpus(text):
    text = text.encode()
    data = text * (SIZE // len(text))
    return data + b"." * (SIZE - len(data))


def main():
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        sys.exit("native Apple Silicon required")
    with tempfile.TemporaryDirectory() as work:
        work = Path(work)
        paths = []
        for name, text in TEXT.items():
            paths.append(work / name)
            paths[-1].write_bytes(corpus(text))
        extra, rust = [], shutil.which("rustc")
        if rust:
            library = work / "libreference.a"
            subprocess.run([rust, "-C", "opt-level=3", "-C", "target-cpu=native", "-C", "panic=abort",
                            utf8_probe.HERE / "utf8_bench.rs", "-o", library], check=True)
            extra = ["-DRUST", library]
        app = work / "utf8_bench"
        subprocess.run(["/usr/bin/clang", *utf8_probe.FLAGS, utf8_probe.HERE / "utf8_bench.c",
                        *utf8_probe.objects(work), *extra, "-o", app], check=True)
        report = json.loads(subprocess.check_output([app, *paths], timeout=300))
    if rust:
        report["rustc"] = subprocess.check_output([rust, "--version"], text=True).strip()
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
