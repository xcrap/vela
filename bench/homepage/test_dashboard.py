"""Keep compiler comparisons separate from three-language elapsed times."""
from pathlib import Path
from statistics import median
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools import home_comparisons as charts


class Dashboard(unittest.TestCase):
    def test_native_medians(self):
        full = charts.read("full.json")
        paired = charts.read("runtime/paired.json")
        rows = dict(charts.native_changes())
        for title, key in (("N-body", "nbody"), ("Mixed allocations", "alloc_churn_mixed"),
                           ("20,000 arena records", "arena_alloc_20k"),
                           ("Nested collections", "nested_map_vec_mut"), ("JSON events", "json_parse")):
            row = rows[title]
            points = paired["cases"][key]["samples"]
            self.assertEqual(row["rounds"], len(points))
            self.assertEqual(row["improved"], sum(p["after"] < p["before"] for p in points))
            for arm in ("before", "after"):
                self.assertAlmostEqual(row[arm], median(p[arm] for p in points) / 1e6)
            rivals = full["cases"][key]["samples"]
            for i, lang in enumerate(("vela", "blood", "rust")):
                self.assertAlmostEqual(row["rivals"][i], median(p["wall_ns"][lang] for p in rivals) / 1e6)

    def test_broken_pairs(self):
        for fault in ("time", "order", "compiler", "checksum", "missing"):
            with self.subTest(fault=fault):
                data = charts.read("runtime/paired.json")
                case = data["cases"]["nbody"]
                if fault == "time":
                    case["samples"][0]["after"] = True
                elif fault == "order":
                    case["samples"][1] = dict(reversed(case["samples"][1].items()))
                elif fault == "compiler":
                    data["builds"]["before"]["environment"]["assembly_sha256"] = ""
                elif fault == "checksum":
                    case["checksum"] = ""
                else:
                    case["samples"].pop()
                with patch.object(charts, "read", return_value=data), self.assertRaises(ValueError):
                    charts.native_changes()

    def test_rival_order_and_timer(self):
        case = charts.read("full.json")["cases"]["nbody"]
        charts.native_medians(case)
        case["samples"][1]["order"] = case["samples"][0]["order"]
        with self.assertRaises(ValueError):
            charts.native_medians(case)
        case = charts.read("full.json")["cases"]["nbody"]
        case["samples"][0]["wall_ns"]["blood"] = False
        with self.assertRaises(ValueError):
            charts.native_medians(case)


if __name__ == "__main__":
    unittest.main()
