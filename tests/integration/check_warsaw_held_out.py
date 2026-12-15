"""Check frozen Warsaw comparisons on synthetic orders."""

import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from stat import S_IMODE
from unittest.mock import patch

import numpy as np

from check_warsaw_owner_maps import records, write_stock
from lock_maps import digest, write_lock
import warsaw_held_out as held_out
import warsaw_owner_maps as warsaw


TRAIN = date(2017, 1, 13)
EVALUATION = (date(2017, 1, 16), date(2017, 1, 17))


def scalar_score(events, owners, workers, cost):
    free = [0] * workers
    jobs = [0] * workers
    waits = []
    for arrival, symbol in sorted((arrival, symbol) for symbol, times in events.items() for arrival in times):
        worker = owners[symbol]
        start = max(free[worker], arrival)
        waits.append(start - arrival)
        free[worker] = start + cost
        jobs[worker] += 1
    return {"jobs": len(waits), "delayed_jobs": sum(wait > 0 for wait in waits), "total_wait_ns": sum(waits),
            "p99_wait_ns": sorted(waits)[(99 * len(waits) + 99) // 100 - 1],
            "max_wait_ns": max(waits), "peak_worker_work_ns": max(jobs) * cost}


class WarsawHeldOutTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.events = {}
        sources = {}
        for index, (symbol, (instrument, _)) in enumerate(warsaw.ORDER_FILES.items(), start=1):
            sessions = {TRAIN: records(TRAIN, instrument, "F" + "A" * index)}
            for day in EVALUATION:
                rows = records(day, instrument, "FAYFMD")
                rows["time"] += np.array([0, 0, 0, 30, 500 + index, 10_000])
                sessions[day] = rows
                self.events.setdefault(day, {})[symbol] = rows["time"][rows["action_type"] != b"F"].tolist()
            _, sha256 = write_stock(self.directory, symbol, sessions)
            sources[symbol] = (instrument, sha256)
        for module in (warsaw, held_out):
            patcher = patch.object(module, "ORDER_FILES", sources)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.lock = warsaw.fit_warsaw_maps(self.directory, (TRAIN,))
        self.pin = self.lock["lock_sha256"]

    def test_cli_replay_matches_scalar_fifo(self):
        lock = self.directory / "fit.json"
        write_lock(lock, self.lock, private=True)
        pin = self.directory / "fit.pin"
        pin.write_text(self.pin + "\n", encoding="ascii")
        first, repeat = (self.directory / name for name in ("evaluation.json", "repeat.json"))
        for output, days in ((first, EVALUATION), (repeat, reversed(EVALUATION))):
            arguments = ["warsaw_held_out", "--data", str(self.directory), "--lock", str(lock),
                         "--lock-pin", str(pin), "--output", str(output)]
            for day in days:
                arguments += ["--evaluation-date", day.isoformat()]
            with patch.object(sys, "argv", arguments):
                held_out.main()
        self.assertEqual(first.read_bytes(), repeat.read_bytes())
        self.assertEqual(S_IMODE(first.stat().st_mode), 0o600)
        report = json.loads(first.read_bytes())
        self.assertEqual(report.pop("report_sha256"), digest(report))
        self.assertNotIn("maps", report)
        self.assertEqual(report["owner_lock_sha256"], self.pin)
        cost = self.lock["cost_ns"]
        for day in EVALUATION:
            for workers in warsaw.WORKER_COUNTS:
                result = report["sessions"][day.isoformat()][str(workers)]
                expected = {method: scalar_score(self.events[day], owners, workers, cost)
                            for method, owners in self.lock["fits"][str(workers)]["maps"].items()}
                self.assertEqual(result["cpu"], expected["cpu"])
                self.assertEqual(result["hash"], expected["hash"])
                self.assertEqual(result["cpu_minus_hash"], {
                    key: value - expected["hash"][key] for key, value in expected["cpu"].items() if key != "jobs"
                })

    def test_ties_and_nearest_rank_percentile(self):
        epoch = warsaw.midnight_ns(EVALUATION[0])
        events = {"A": np.array([epoch] * 51), "B": np.array([epoch] * 50)}
        owners = {"A": 1, "B": 1}
        score = held_out.score(held_out.ordered_arrivals(events, owners, 4), 300)
        self.assertEqual(score["p99_wait_ns"], 29_700)
        self.assertEqual(score["max_wait_ns"], 30_000)
        reversed_groups = held_out.ordered_arrivals(dict(reversed(list(events.items()))), owners, 4)
        self.assertEqual(score, held_out.score(reversed_groups, 300))

    def test_cost_sweep_uses_frozen_maps_and_matches_scalar_fifo(self):
        lock, pin, baseline_path, target = (
            self.directory / name for name in ("fit.json", "fit.pin", "baseline.json", "sweep.json")
        )
        baseline = held_out.evaluate(self.directory, self.lock, self.pin, EVALUATION)
        write_lock(lock, self.lock, private=True)
        write_lock(baseline_path, baseline, private=True)
        pin.write_text(self.pin + "\n", encoding="ascii")
        arguments = ["warsaw_held_out", "--data", str(self.directory), "--lock", str(lock),
                     "--lock-pin", str(pin), "--baseline-report", str(baseline_path), "--output", str(target)]
        with patch.object(sys, "argv", arguments):
            held_out.main()
        self.assertEqual(S_IMODE(target.stat().st_mode), 0o600)
        sweep = json.loads(target.read_bytes())
        self.assertEqual(sweep.pop("report_sha256"), digest(sweep))
        self.assertEqual(sweep["owner_lock_sha256"], self.pin)
        self.assertEqual(sweep["baseline_report_sha256"], baseline["report_sha256"])
        costs = [50, 100, 225, 300, 375, 600, 1000]
        self.assertEqual(sweep["costs_ns"], costs)
        self.assertEqual(sweep["stress_costs_ns"], [600, 1000])
        self.assertEqual(set(sweep["sessions"]), set(baseline["sessions"]))
        for day in EVALUATION:
            results = sweep["sessions"][day.isoformat()]
            self.assertEqual(results["300"], baseline["sessions"][day.isoformat()])
            self.assertEqual(set(results), {str(cost) for cost in costs})
            for cost in costs:
                for workers in warsaw.WORKER_COUNTS:
                    comparison = results[str(cost)][str(workers)]
                    maps = self.lock["fits"][str(workers)]["maps"]
                    for method, owners in maps.items():
                        self.assertEqual(comparison[method], scalar_score(self.events[day], owners, workers, cost))
                    self.assertEqual(comparison["cpu_minus_hash"], {
                        key: value - comparison["hash"][key] for key, value in comparison["cpu"].items()
                        if key != "jobs"
                    })
            self.assertLess(results["50"]["2"]["cpu"]["p99_wait_ns"], results["1000"]["2"]["cpu"]["p99_wait_ns"])

    def test_cost_sweep_rejects_a_mismatched_baseline(self):
        baseline = held_out.evaluate(self.directory, self.lock, self.pin, EVALUATION)
        baseline["sessions"][EVALUATION[0].isoformat()]["2"]["cpu"]["jobs"] += 1
        with self.assertRaisesRegex(ValueError, "baseline report digest"):
            held_out.evaluate_costs(self.directory, self.lock, self.pin, baseline)
        baseline.pop("report_sha256")
        baseline["report_sha256"] = digest(baseline)
        with self.assertRaisesRegex(ValueError, "300 ns replay differs"):
            held_out.evaluate_costs(self.directory, self.lock, self.pin, baseline)

        baseline["owner_lock_sha256"] = "0" * 64
        baseline.pop("report_sha256")
        baseline["report_sha256"] = digest(baseline)
        with self.assertRaisesRegex(ValueError, "does not match the frozen lock and cost"):
            held_out.evaluate_costs(self.directory, self.lock, self.pin, baseline)

    def test_rejects_bad_dates_pins_maps_and_sources(self):
        for dates in ((TRAIN,), (TRAIN, *EVALUATION), (EVALUATION[0], EVALUATION[0]), (date(2018, 1, 1),)):
            with self.subTest(dates=dates), self.assertRaisesRegex(ValueError, "after every training date"):
                held_out.evaluate(self.directory, self.lock, self.pin, dates)
        with self.assertRaisesRegex(ValueError, "missing order table"):
            held_out.evaluate(self.directory, self.lock, self.pin, (date(2017, 1, 18),))
        with self.assertRaisesRegex(ValueError, "recorded digest"):
            held_out.evaluate(self.directory, self.lock, "0" * 64, EVALUATION)

        owner = self.lock["fits"]["2"]["maps"]["cpu"]
        owner["KGHM"] ^= 1
        self.lock.pop("lock_sha256")
        edited_pin = digest(self.lock)
        self.lock["lock_sha256"] = edited_pin
        with self.assertRaisesRegex(ValueError, "recorded digest"):
            held_out.evaluate(self.directory, self.lock, self.pin, EVALUATION)
        with self.assertRaisesRegex(ValueError, "invalid owner map"):
            held_out.evaluate(self.directory, self.lock, edited_pin, EVALUATION)

        with (self.directory / "KGHM_lob_2017_zlib.h5").open("ab") as source:
            source.write(b"altered")
        owner["KGHM"] ^= 1
        self.lock["lock_sha256"] = self.pin
        with self.assertRaisesRegex(ValueError, "SHA-256 does not match"):
            held_out.evaluate(self.directory, self.lock, self.pin, EVALUATION)


if __name__ == "__main__":
    unittest.main()
