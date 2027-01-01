"""Run with python3.12 -B bench/io/test_corpus.py."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import corpus  # noqa: E402


class Corpus(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data, self.scale = Path(folder.name), "small"

    def test_every_small_corpus_matches_its_pin(self):
        for name in corpus.MAKERS:
            path = corpus.get(self, name)
            self.assertEqual(path, corpus.get(self, name))
            self.assertEqual(path.parent.name, "corpus-small")
        self.assertEqual(sorted(p.name for p in path.parent.iterdir()), sorted(corpus.MAKERS))

    def test_every_scale_is_pinned(self):
        self.assertEqual(set(corpus.PINS), {(s, n) for s in corpus.SIZES for n in corpus.MAKERS})

    def test_notices_any_change(self):
        for name, target in (("log", ""), ("source", "empty.vel")):
            path = corpus.get(self, name)
            with (path / target if target else path).open("ab") as file:
                file.write(b"x")
            with self.assertRaisesRegex(ValueError, "expected"):
                corpus.get(self, name)


if __name__ == "__main__":
    unittest.main()
