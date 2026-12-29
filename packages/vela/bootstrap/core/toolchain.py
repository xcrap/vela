"""Paths and ELF architecture for the selected self-hosted Linux tools."""
import os
from pathlib import Path
import platform

ROOT = Path(__file__).resolve().parents[4]
X86 = platform.machine() == "x86_64" and os.getenv("VELA_REFERENCE_ARM64") != "1"
EMULATE = not X86 and platform.machine() == "x86_64"
MACHINE = 62 if X86 else 183
BIN = ROOT / (".build/x86_64" if X86 else ".build")
TARGET = "x86_64-linux-gnu" if X86 else "aarch64-linux-gnu"
SEED = "linux-x86_64" if X86 else "linux-arm64"
