"""Keep compiler comparisons separate from three-language elapsed times."""
import json
from pathlib import Path
from statistics import median
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools import home_comparisons as charts


class Dashboard(unittest.TestCase):
    def test_stream_medians_and_coverage(self):
        reports = [json.loads((charts.CURRENT / "public/streams" / name).read_bytes())
                   for name in ("wall.json", "numbers-wall.json", "extended-wall.json")]
        repeats = [json.loads((charts.CURRENT / "public/streams" / name).read_bytes())
                   for name in ("primary-second.json", "numbers-second.json", "extended-second.json")]
        board = charts.home_json.stream_table(reports, repeats)
        self.assertEqual(board.count("data-cost="), 168)
        for samples, block in zip((reports, repeats), board.split('<details'), strict=True):
            rows = [r for report in samples for r in report["rows"].values()]
            for rival in ("blood", "rust"):
                leads = sum(median(row["ns"]["vela"]) < median(row["ns"][rival]) for row in rows)
                self.assertIn(f"{rival.title()} on <strong>{leads} of 21</strong>", block)
        repeats[1]["rows"]["science.json"]["passes"] += 1
        with self.assertRaisesRegex(ValueError, "Incomplete JSON stream"):
            charts.home_json.stream_table(reports, repeats)
        repeats[1]["rows"]["science.json"]["passes"] -= 1
        repeats[-1]["rows"]["mixed.json"]["bytes"] += 1
        with self.assertRaisesRegex(ValueError, "changed work"):
            charts.home_json.stream_table(reports, repeats)
        costs = charts.home_json.stream_rows(reports)
        for label, key in (("Mixed · 119 MB", "mixed"), ("Mixed · 16 MiB", "mixed-16m")):
            row = reports[-1]["rows"][key + ".json"]
            self.assertEqual(costs[label][0], median(row["ns"]["vela"]) / row["passes"] / 1e6)
        row = reports[1]["rows"]["exponents.json"]
        row["median_ns"]["blood"] += 1
        with self.assertRaisesRegex(ValueError, "Bad elapsed samples"):
            charts.home_json.stream_rows(reports)
        row["median_ns"]["blood"] -= 1
        saved = row["ns"].pop("rust")
        with self.assertRaisesRegex(ValueError, "Incomplete JSON stream"):
            charts.home_json.stream_rows(reports)
        row["ns"]["rust"] = saved
        reports[-1]["revision"] += "-mismatch"
        with self.assertRaisesRegex(ValueError, "Inconsistent JSON stream runs"):
            charts.home_json.stream_rows(reports)

    def test_writing_medians(self):
        report = json.loads((charts.CURRENT / "public/streams/expanded.json").read_bytes())
        board = charts.home_json.table(report)
        self.assertEqual(board.count("data-cost="), 40)
        case = report["cases"]["minify records"]
        # The unchecked compactor must never win the validating column.
        case["samples"]["simdjson minify"]["cpu_ns"] = [1] * len(case["samples"]["vela"]["cpu_ns"])
        case["summary"]["simdjson minify"]["cpu_ns_per_byte"] = 1 / case["bytes"]
        self.assertEqual(board, charts.home_json.table(report))
        case["summary"]["vela"]["cpu_ns_per_byte"] += 1
        with self.assertRaisesRegex(ValueError, "Incorrect median"):
            charts.home_json.table(report)

    def test_complete_writing_cycles(self):
        report = json.loads((charts.CURRENT / "public/streams/expanded.json").read_bytes())
        case = report["cases"]["minify records"]
        order = charts.home_json.latin.complete(list(case["samples"]), report["turns"])
        self.assertEqual(len(order), 24)
        case["order"] = order
        for worker, data in case["samples"].items():
            data["cpu_ns"] = [5] * len(order)
            case["summary"][worker]["cpu_ns_per_byte"] = 5 / case["bytes"]
        charts.home_json.table(report)
        case["order"] = order[:-1]
        with self.assertRaisesRegex(ValueError, "worker order"):
            charts.home_json.table(report)
        case["order"] = order
        case["samples"]["vela"]["cpu_ns"].pop()
        with self.assertRaisesRegex(ValueError, "Bad CPU samples"):
            charts.home_json.table(report)

    def test_writing_repeat(self):
        path = charts.CURRENT / "public/streams"
        first, repeat = [json.loads((path / f).read_bytes()) for f in ("expanded.json", "expanded-longer.json")]
        costs = charts.home_json.writing_repeat(first, repeat)
        self.assertIn("Quote one long string", costs)
        board = charts.home_json.table(first, repeat)
        self.assertEqual(board.count("data-cost="), 4 * (10 + len(costs)))
        self.assertIn('id="batch-repeat"', board)
        repeat["cases"]["quote long"]["input_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "changed workers or inputs"):
            charts.home_json.writing_repeat(first, repeat)

    def test_writing_requires_irregular_input(self):
        report = json.loads((charts.CURRENT / "public/streams/expanded.json").read_bytes())
        del report["cases"]["minify irregular"]
        with self.assertRaisesRegex(ValueError, "Unexpected JSON output protocol"):
            charts.home_json.table(report)

    def test_writing_requires_every_worker_and_turn(self):
        report = json.loads((charts.CURRENT / "public/streams/expanded.json").read_bytes())
        case = report["cases"]["filter records"]
        case["samples"]["blood typed"]["cpu_ns"].pop()
        with self.assertRaisesRegex(ValueError, "Bad CPU samples"):
            charts.home_json.table(report)
        del case["samples"]["blood typed"]
        with self.assertRaisesRegex(ValueError, "Incomplete measurement"):
            charts.home_json.table(report)

    def test_direct_board(self):
        for group in json.loads(charts.render()):
            for row in group["rows"]:
                self.assertNotIn("paired", row)
                names = [entry["label"].split()[0] for entry in row["series"]]
                self.assertEqual(names[:3], ["Vela", "Blood", "Rust"])
        full = (charts.CURRENT / "full.json").read_bytes()
        repeat = json.loads((charts.CURRENT / "repeat.json").read_bytes())
        board = charts.native_table(full, repeat)
        for rival in ("rust", "blood"):
            times = [case["median_ns"] for case in json.loads(full)["cases"].values()]
            ahead = sum(ns["vela"] < ns[rival] for ns in times)
            behind = sum(ns["vela"] > ns[rival] for ns in times)
            self.assertIn(f"Ahead of {rival.title()}</span><b>{ahead} / 41</b>", board)
            self.assertEqual(board.count(f" data-behind-{rival}"), behind)
        gaps = []
        for case in json.loads(full)["cases"].values():
            ns = case["median_ns"]
            gaps.append(ns["vela"] / min(ns["blood"], ns["rust"]) - 1)
        self.assertEqual(board.count('data-result="ahead"'), sum(x < 0 for x in gaps))
        self.assertEqual(board.count('data-result="behind"'), sum(x > 0 for x in gaps))
        self.assertEqual(board.count('data-result="tied"'), gaps.count(0))
        self.assertEqual(board.count('<th scope="row">'), 41 + 25)
        self.assertEqual(board.count('Vela gap</th>'), 2)
        second = board.split('id="repeat"', 1)[1]
        leading_list, trailing_list = second.split("<strong>Trailed twice", 1)
        first = json.loads(full)["cases"]
        confirmed = 0
        trailing = 0
        for name, row in repeat["cases"].items():
            ns = row["median_ns"]
            leads = all(times["vela"] < times[rival]
                        for times in (ns, first[name]["median_ns"]) for rival in ("blood", "rust"))
            self.assertEqual(f"<code>{name}</code>" in leading_list, leads)
            confirmed += int(leads)
            last = all(times["vela"] > times[rival]
                       for times in (ns, first[name]["median_ns"]) for rival in ("blood", "rust"))
            self.assertEqual(f"<code>{name}</code>" in trailing_list, last)
            trailing += int(last)
            self.assertEqual('data-trailed-twice><th scope="row">' + name + '</th>' in board, last)
            gap = ns["vela"] / min(ns["blood"], ns["rust"]) - 1
            label = f"{abs(gap):.1%}" if abs(gap) >= .0005 else "&lt;0.1%"
            expected = ("+" if gap > 0 else "−") + label if gap else "Equal"
            target, values = second.split(f'">{name}</a>', 1)
            self.assertIn(f'<td>{expected}</td>', values.split('</tr>', 1)[0])
            self.assertIn('id="' + target.rsplit('href="#', 1)[1] + '"', board)
        self.assertEqual(board.count(" data-led-twice"), confirmed)
        self.assertEqual(board.count(" data-trailed-twice"), trailing)
        self.assertIn(f"25 workloads · {confirmed} led twice · {trailing} trailed twice", second)
        with self.assertRaises(ValueError):
            charts.native_table(full + b" ", repeat)
        # A different valid full-suite case must not replace the drain check.
        altered = repeat["cases"].copy()
        altered.pop("vec_push_pop")
        altered["vec_sum_i64"] = first["vec_sum_i64"]
        with self.assertRaisesRegex(ValueError, "repeat suite"):
            charts.native_table(full, {**repeat, "cases": altered})
        next(iter(repeat["cases"].values()))["checksum"] = "changed"
        with self.assertRaises(ValueError):
            charts.native_table(full, repeat)

    def test_filtered_gaps_use_each_rival_before_rounding(self):
        full = json.loads((charts.CURRENT / "full.json").read_bytes())
        for name, case in full["cases"].items():
            ns = case["median_ns"]
            row = charts.elapsed_table({name: case}, 1, "full")
            for rival in ("blood", "rust"):
                attr = f'data-behind-{rival}="'
                if ns["vela"] > ns[rival]:
                    self.assertIn(attr, row)
                    gap = float(row.split(attr)[1].split('"')[0])
                    self.assertEqual(gap, ns["vela"] / ns[rival] - 1)
                else:
                    self.assertNotIn(attr, row)

    def test_repeat_requires_two_outright_leads(self):
        win = dict(vela=9, blood=10, rust=12)
        self.assertTrue(charts.led_twice(win, win))
        for rival in ("blood", "rust"):
            for time in (8, 9):
                missed = {**win, rival: time}
                self.assertFalse(charts.led_twice(win, missed))
                self.assertFalse(charts.led_twice(missed, win))

    def test_score_excludes_ties(self):
        cases = dict(tied=dict(median_ns=dict(vela=10, rust=10, blood=11)),
                     split=dict(median_ns=dict(vela=10, rust=11, blood=9)))
        board = charts.native_score(cases)
        self.assertIn("Ahead of Rust</span><b>1 / 2</b>", board)
        self.assertIn("Ahead of Blood</span><b>1 / 2</b>", board)
        self.assertIn("Ahead of both</span><b>0 / 2</b>", board)

    def test_last_requires_two_outright_losses(self):
        last = dict(vela=12, blood=9, rust=10)
        self.assertTrue(charts.trailed_twice(last, last))
        for rival in ("blood", "rust"):
            for time in (12, 13):
                other = {**last, rival: time}
                self.assertFalse(charts.trailed_twice(last, other))
                self.assertFalse(charts.trailed_twice(other, last))

    def test_direct_orders(self):
        def read(name):
            report = json.loads((charts.CURRENT / "public" / name).read_bytes())
            series = report["rows"]["source"] if name == charts.CLI else report
            series["order"][0] = series["order"][1]
            return report
        with self.assertRaises(ValueError):
            list(charts.commands(read))
        with self.assertRaises(ValueError):
            charts.streams(read)

    def test_native_medians(self):
        full = charts.read("full.json")
        paired = charts.read("runtime/paired.json")
        rows = dict(charts.native_changes())
        for title, key in (("Bitset intersection", "bitset_and"),
                           ("Service dispatch", "service_dispatch"),
                           ("Filter and fold", "closure_hof_chain"),
                           ("Error propagation", "fails_propagate"),
                           ("Format integers", "u64_to_str"),
                           ("Parse integers", "str_to_u64"),
                           ("Varint codec", "wire_varint_codec"),
                           ("N-body", "nbody"), ("Mixed allocations", "alloc_churn_mixed"),
                           ("20,000 arena records", "arena_alloc_20k"),
                           ("Nested collections", "nested_map_vec_mut"), ("JSON events", "json_parse"),
                           ("Append text", "str_push"), ("Join strings", "str_join"),
                           ("Split lines", "str_split_lines")):
            row = rows[title]
            points = paired["cases"][key]["samples"]
            self.assertEqual(row["rounds"], len(points))
            self.assertEqual(row["improved"], sum(p["after"] < p["before"] for p in points))
            for arm in ("before", "after"):
                self.assertAlmostEqual(row[arm], median(p[arm] for p in points) / 1e6)
            rivals = full["cases"][key]["samples"]
            for i, lang in enumerate(("vela", "blood", "rust")):
                self.assertAlmostEqual(row["rivals"][i], median(p["wall_ns"][lang] for p in rivals) / 1e6)

    def test_array_comparison(self):
        path = "runtime/arena.json"
        trial = charts.read(path)
        case = trial["cases"]["arena_alloc_20k"]
        times = [r["after"] for r in case["samples"]]
        html = charts.arena_table("/")
        self.assertIn(f">{median(times) / 1e6:.4f}<", html)
        self.assertIn('id="array-reuse"', html)
        original = charts.read
        with patch.object(charts, "read", lambda key: trial if key == path else original(key)):
            for samples, bad in ((trial["process_us"], 0), (case["minor_faults"], -1),
                                 (case["samples"], True)):
                value = samples[0]["after"]
                samples[0]["after"] = bad
                with self.assertRaises(ValueError):
                    charts.arena_table("/")
                samples[0]["after"] = value
            trial["order"].reverse()
            with self.assertRaises(ValueError):
                charts.arena_table("/")


    def test_isolated_packet_checks(self):
        path = "runtime/packets.json"
        doc = charts.read(path)
        original = charts.read
        with patch.object(charts, "read", lambda key: doc if key == path else original(key)):
            sample = doc["samples"][1]
            for key, invalid in (("cpu_ns", [1, -1]), ("result_u64", "bad"), ("first", 1)):
                value = sample[key]
                sample[key] = invalid
                with self.assertRaises(ValueError):
                    charts.packet_table("/")
                sample[key] = value


    def test_packet_batches(self):
        path = "runtime/interleaved.json"
        doc = charts.read(path)
        case = doc["cases"][-1]
        html = charts.packet_table("/")
        self.assertEqual(html.count('<th scope="row">'), 9)
        self.assertIn("7 · Heavy mix", html)
        calls = case["batch"]
        times = [s["after"]["packet_ns"] for s in case["samples"][1:]]
        self.assertIn(f">{median(times) / (calls * 1e6):.3f}<", html)
        original = charts.read
        with patch.object(charts, "read", lambda key: doc if key == path else original(key)):
            sample = case["samples"][1]["before"]
            for key, invalid in (("packet_ns", 0), ("result", "bad"), ("faults", -1)):
                value = sample[key]
                sample[key] = invalid
                with self.assertRaises(ValueError):
                    charts.packet_table("/")
                sample[key] = value
            case["samples"].pop()
            with self.assertRaises(ValueError):
                charts.packet_table("/")


    def test_latest_pairs(self):
        rows = charts.latest_changes()
        self.assertEqual([name for name, _ in rows], ["Mixed allocations", "N-body", "JSON events"])
        path = "arrays/paired.json"
        report = charts.read(path)
        original = charts.read
        with patch.object(charts, "read", lambda key: report if key == path else original(key)):
            report["cases"]["json_parse"]["samples"][0]["after"] = False
            with self.assertRaises(ValueError):
                charts.latest_changes()

    def test_nbody_repeat(self):
        path = "arrays/repeat.json"
        report = charts.read(path)
        case = report["cases"]["nbody"]
        html = charts.nbody_table("/")
        self.assertIn('id="nbody"', html)
        self.assertIn(f'>{case["median_ns"]["vela"] / 1e6:,.3f}<', html)
        original = charts.read
        with patch.object(charts, "read", lambda key: report if key == path else original(key)):
            saved = case["checksum"]
            case["checksum"] = None
            with self.assertRaises(ValueError):
                charts.nbody_table("/")
            case["checksum"] = saved
            case["samples"].pop()
            with self.assertRaises(ValueError):
                charts.nbody_table("/")

    def test_nbody_versions(self):
        path = "fold/versions.json"
        report = charts.read(path)
        original = charts.read
        with patch.object(charts, "read", lambda key: report if key == path else original(key)):
            report["wall_ns"][0]["counted"] = 0
            with self.assertRaises(ValueError):
                charts.nbody_table("/")

    def test_process_cpu(self):
        html = charts.process_table(cpu=True)
        self.assertIn('id="process-cpu"', html)
        self.assertEqual(html.count('<th scope="row">'), len(charts.RUNTIME))
        row = html.split(">N-body</th>")[1].split("</tr>")[0]
        original = charts.read
        for path in ("runtime/paired.json", "runtime/pinned.json"):
            trial = original(path)
            samples = trial["cases"]["nbody"]["process_us"]
            for arm in ("before", "after"):
                self.assertIn(f'>{median(pair[arm] for pair in samples) / 1000:,.3f}<', row)
            with patch.object(charts, "read", lambda key: trial if key == path else original(key)):
                value = samples[0]["after"]
                for invalid in (0, -2, True, 1.5):
                    samples[0]["after"] = invalid
                    with self.assertRaises(ValueError):
                        charts.process_table(cpu=True)
                samples[0]["after"] = value
                samples.reverse()
                with self.assertRaises(ValueError):
                    charts.process_table(cpu=True)

    def test_fault_counts(self):
        html = charts.process_table(cpu=False)
        self.assertEqual(html.count('<th scope="row">'), len(charts.RUNTIME))
        for filename in ("runtime/paired.json", "runtime/pinned.json"):
            doc = charts.read(filename)
            counts = doc["cases"]["alloc_churn_mixed"]["minor_faults"]
            row = html.split(">Mixed allocations</th>")[1].split("</tr>")[0]
            for arm in ("before", "after"):
                self.assertIn(f'>{median(pair[arm] for pair in counts):,.1f}<', row)
            original = charts.read
            with patch.object(charts, "read", lambda path: doc if path == filename else original(path)):
                for value in (True, -1, 0.5):
                    counts[0]["before"] = value
                    with self.assertRaises(ValueError):
                        charts.process_table(cpu=False)
                counts.pop(0)
                with self.assertRaises(ValueError):
                    charts.process_table(cpu=False)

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

    def test_repeat_strips(self):
        for group, total in (("memory", 15), ("parsing", 6)):
            rows = list(charts.repeat_rows(group))
            self.assertEqual(len(rows), total)
            for i, (_, first, second) in enumerate(rows):
                rounds = 8 if group == "parsing" and i < 3 else 12
                for strip in (first, second):
                    self.assertEqual(strip.count('title="Pair '), rounds)
                    self.assertIn(f"{strip.count('quicker')} / {rounds}", strip)
        ties = charts.run_summary([(1, 1)] * 12, 1)
        self.assertIn("0 / 12", ties)
        self.assertEqual(ties.count('class="equal"'), 12)
        for series in ([(1, 2)] * 11, [(1, True)] * 12, [(-1, 2)] * 12):
            with self.assertRaises(ValueError):
                charts.run_summary(series, 1)

    def test_repeat_provenance(self):
        for group, source, field in (("memory", "runtime/pinned.json", "builds"),
                                     ("parsing", "media/pinned.json", "rounds"),
                                     ("parsing", "streams/clocks.json", "paired_sha256")):
            with self.subTest(group=group):
                data = charts.read(source)
                data[field] = None
                original = charts.read
                with patch.object(charts, "read", lambda path: data if path == source else original(path)):
                    with self.assertRaises(ValueError):
                        list(charts.repeat_rows(group))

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
