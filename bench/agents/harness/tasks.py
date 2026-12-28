"""Load tasks. Solutions are read by the host only and never reach an agent."""
import json
from pathlib import Path

from .files import digest

HERE = Path(__file__).resolve().parents[1]
TASKS = HERE / "tasks"
SCAFFOLD = HERE / "scaffold"
LANGUAGES = ("vela", "rust", "blood")
KINDS = ("new", "fix", "change")
CASE_KEYS = {"name", "args", "files", "dirs", "exit", "stdout", "stderr_has", "after", "absent"}


class TaskError(Exception):
    pass


def tree(root):
    """Map relative paths to bytes for every regular file below root."""
    root = Path(root)
    if not root.is_dir():
        return {}
    return {str(p.relative_to(root)): p.read_bytes()
            for p in sorted(root.rglob("*")) if p.is_file() and p.name != ".DS_Store"}


def content(spec):
    """File contents in a case: text, {"hex": ...} or {"text": ..., "times": n}."""
    if isinstance(spec, str):
        return spec.encode()
    if "hex" in spec:
        return bytes.fromhex(spec["hex"])
    return spec["text"].encode() * spec["times"]


class Task:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.id = self.folder.name
        meta = json.loads((self.folder / "task.json").read_text())
        self.title, self.kind, self.covers = meta["title"], meta["kind"], meta["covers"]
        self.prompt = (self.folder / "prompt.md").read_text()
        self.cases = json.loads((self.folder / "cases.json").read_text())
        self.check()

    def check(self):
        if self.kind not in KINDS:
            raise TaskError(f"{self.id}: unknown kind {self.kind}")
        names = [c.get("name") for c in self.cases]
        if len(set(names)) != len(names) or not all(names):
            raise TaskError(f"{self.id}: every case needs its own name")
        for case in self.cases:
            extra = set(case) - CASE_KEYS
            if extra:
                raise TaskError(f"{self.id}/{case['name']}: unknown keys {sorted(extra)}")
            if "exit" not in case or "stdout" not in case:
                raise TaskError(f"{self.id}/{case['name']}: exit and stdout are required")
            if case["exit"] and case["stdout"]:
                raise TaskError(f"{self.id}/{case['name']}: a failure prints nothing to stdout")
        if self.kind != "new":
            for lang in LANGUAGES:
                if not (self.folder / "start" / lang).is_dir():
                    raise TaskError(f"{self.id}: no starting files for {lang}")

    def start(self, lang):
        own = self.folder / "start" / lang
        return tree(own if own.is_dir() else SCAFFOLD / lang)

    def wrong_names(self, lang):
        root = self.folder / "solutions" / lang / "wrong"
        return sorted(p.name for p in root.iterdir() if p.is_dir()) if root.is_dir() else []

    def solution(self, lang, wrong=None):
        """Starting files, overlaid by the reference, overlaid by a wrong variant."""
        base = self.folder / "solutions" / lang
        reference = tree(base / "reference")
        if not reference:
            raise TaskError(f"{self.id}: no {lang} reference")
        files = {**self.start(lang), **reference}
        if wrong:
            overlay = tree(base / "wrong" / wrong)
            if not overlay:
                raise TaskError(f"{self.id}: no {lang} variant {wrong}")
            files.update(overlay)
        return files

    def hash(self, lang):
        """Everything that can change a score, excluding the solutions."""
        return digest({"prompt": self.prompt.encode(),
                       "cases": json.dumps(self.cases, sort_keys=True).encode(),
                       **{"start/" + k: v for k, v in self.start(lang).items()}})


def load(ids=None):
    known = sorted(p.name for p in TASKS.iterdir() if (p / "task.json").is_file())
    for name in ids or []:
        if name not in known:
            raise TaskError(f"unknown task {name}; choose from {', '.join(known)}")
    return [Task(TASKS / name) for name in known if not ids or name in ids]
