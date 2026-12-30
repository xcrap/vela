"""Publish the installer and manual checksum for an already packaged archive."""
import argparse
import hashlib
from pathlib import Path


def prepare(site):
    archive = site / "download/vela.tar.gz"
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    template = Path(__file__).with_name("install.sh").read_text()
    if template.count("__VELA_SHA256__") != 1:
        raise ValueError("expected one archive digest placeholder in tools/install.sh")
    (site / "install.sh").write_text(template.replace("__VELA_SHA256__", digest))
    (archive.parent / "vela.tar.gz.sha256").write_text(f"{digest}  {archive.name}\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", type=Path, help="directory containing download/vela.tar.gz")
    prepare(parser.parse_args().site)
