"""Verify Warsaw trace identities, counterfactuals, and private output."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from stat import S_IMODE
from unittest.mock import patch

from check_warsaw_owner_maps import records, write_stock
from check_warsaw_quote_misses import DAY, TRAIN, order_rows
from lock_maps import digest, write_lock
import warsaw_held_out as held_out
import warsaw_owner_maps as warsaw
import warsaw_quote_miss_traces as attribution
import warsaw_quote_misses as scoring
import warsaw_quote_replay as replay
import warsaw_stress_causes as causes


class WarsawTraceTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        sources = {}
        for instrument, symbol in enumerate(("AAA", "DDD"), 1):
            _, sha256 = write_stock(self.directory, symbol, {
                TRAIN: records(TRAIN, instrument, "FA"), DAY: order_rows(instrument),
            })
            sources[symbol] = (instrument, sha256)
        for module in (warsaw, held_out, replay, scoring):
            patcher = patch.object(module, "ORDER_FILES", sources)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.lock = warsaw.fit_warsaw_maps(self.directory, [TRAIN])
        self.pin = self.lock["lock_sha256"]
        self.ledger = self.directory / "quotes.tsv"
        replay.replay(EXECUTABLE, self.directory, [DAY], self.ledger)
        self.scores = scoring.evaluate(self.directory, self.lock, self.pin, self.ledger)

    def test_full_trace_retains_completed_jobs_and_tie_order(self):
        lock, pin, scores, output = (self.directory / name for name in ("lock.json", "pin", "scores.json", "trace.json"))
        write_lock(lock, self.lock, private=True)
        write_lock(scores, self.scores, private=True)
        pin.write_text(self.pin + "\n", encoding="ascii")
        arguments = ["warsaw_quote_miss_traces", "--data", str(self.directory), "--lock", str(lock),
                     "--lock-pin", str(pin), "--ledger", str(self.ledger), "--score-report", str(scores),
                     "--output", str(output)]
        with patch.object(sys, "argv", arguments):
            attribution.main()
        self.assertEqual(S_IMODE(output.stat().st_mode), 0o600)
        report = json.loads(output.read_bytes())
        self.assertEqual(report, attribution.evaluate(self.directory, self.lock, self.pin, self.ledger, self.scores))
        self.assertEqual(report.pop("report_sha256"), digest(report))
        self.assertEqual(report["score_report_sha256"], self.scores["report_sha256"])
        day = report["sessions"][DAY.isoformat()]
        asc = day["symbol_ascending"]["300"]["2"]
        desc = day["symbol_descending"]["300"]["2"]
        self.assertEqual(asc["cpu"], [])
        self.assertEqual(len(asc["hash"]), 3)
        self.assertIn(("DDD", 5), {(row["symbol"], row["barrier_row"]) for row in asc["hash"]})
        self.assertIn(("AAA", 5), {(row["symbol"], row["barrier_row"]) for row in desc["hash"]})
        row = next(row for row in asc["hash"] if (row["symbol"], row["barrier_row"]) == ("AAA", 7))
        self.assertEqual(row["successor_row"], 8)
        self.assertEqual(row["added_delay_ns"], 400)
        self.assertEqual([(job["symbol"], job["source_row"], job["role_at_barrier"], job["remaining_ns"])
                          for job in row["preceding"]], [
            ("AAA", 5, "completed_before_arrival", 0),
            ("DDD", 5, "completed_before_arrival", 0),
            ("AAA", 6, "in_service", 100),
            ("DDD", 6, "queued_ahead", 300),
        ])
        self.assertTrue(all(job["action"] == "M" for job in row["preceding"]))
        self.assertEqual(row["remove_each_rival"]["DDD"], {
            "finish_ns": row["isolated_finish_ns"], "advance_ns": 400, "rescued": True,
        })
        self.assertEqual(row["minimal_rescuing_sets"], [["DDD"]])

    def test_stress_grid_controls_and_scope(self):
        args = self.directory, self.lock, self.pin, self.ledger
        scores = scoring.evaluate(*args, stress=True)
        self.assertEqual(scores["scope"], "warsaw_quote_lifetime_misses_stress")
        self.assertEqual(scores["costs_ns"], [300, 1000, 2000, 4000, 8000, 16000, 32000,
                                             64000, 128000, 256000, 512000, 1024000])
        for tie in scoring.TIE_ORDERS:
            for cost in ("300", "1000"):
                self.assertEqual(scores["pooled"][tie][cost], self.scores["pooled"][tie][cost])
        for report, stress in ((scores, False), (self.scores, True)):
            with self.assertRaisesRegex(ValueError, "frozen replay"):
                attribution.evaluate(*args, report, stress=stress)
        traces = attribution.evaluate(*args, scores, stress=True)
        self.assertEqual(traces["scope"], "warsaw_recoverable_miss_traces_stress")
        self.assertEqual(traces["costs_ns"], scores["costs_ns"])
        self.assertEqual(traces["pooled"]["symbol_ascending"]["1024000"]["2"]["hash"]["recoverable_misses"], 0)

    def test_stress_cause_groups_and_deadline_equality(self):
        jobs = [{"symbol": symbol, "source_row": i, "arrival_ns": 0, "finish_ns": i * 100,
                 "action": "M", "role_at_barrier": "completed_before_arrival" if i == 1 else "queued_ahead"}
                for i, symbol in enumerate(("BBB", "AAA", "BBB"), 1)]
        row = {"symbol": "AAA", "busy_begin_ns": 0, "arrival_ns": 100, "preceding": jobs,
               "deadline_ns": 300, "finish_ns": 400, "isolated_finish_ns": 200,
               "minimal_rescuing_sets": [["BBB"]]}
        result = causes.explain(row, 100)
        self.assertEqual(result["mechanism"], "both_required")
        self.assertEqual(result["example_indices"], [0, 2])
        self.assertFalse(any(job["rescued"] for job in result["individual_effects"]))
        row["deadline_ns"] = 301
        result = causes.explain(row, 100)
        self.assertEqual(result["mechanism"], "either_group")
        self.assertEqual(result["minimum_rival_jobs"], 1)
        row["isolated_finish_ns"] += 1
        with self.assertRaisesRegex(ValueError, "invalid recoverable"):
            causes.explain(row, 100)

    def test_stress_cause_identity_and_scope(self):
        args = self.directory, self.lock, self.pin, self.ledger
        scores = scoring.evaluate(*args, stress=True)
        traces = attribution.evaluate(*args, scores, stress=True)
        result = causes.analyze(traces)
        self.assertEqual(result, causes.analyze(json.loads(json.dumps(traces, sort_keys=True))))
        self.assertEqual(result["trace_sha256"], traces["report_sha256"])
        self.assertLess(result["distinct_barriers"], len(result["cases"]))
        self.assertEqual(sum(s["misses"] for s in result["summary"]), len(result["cases"]))
        self.assertTrue(any(s["only_this_tie_order"] for s in result["summary"]))
        self.assertTrue(any(s["only_this_map"] for s in result["summary"]))
        self.assertEqual(result.pop("report_sha256"), digest(result))
        with self.assertRaisesRegex(ValueError, "stress traces"):
            causes.analyze(attribution.evaluate(*args, self.scores))

    def test_score_report_checksum_and_reconciliation(self):
        selected = self.scores["sessions"][DAY.isoformat()]["comparisons"]["symbol_ascending"]["300"]["2"]
        selected["total"]["hash_isolation_recoverable"] -= 1
        with self.assertRaisesRegex(ValueError, "report digest"):
            attribution.evaluate(self.directory, self.lock, self.pin, self.ledger, self.scores)
        del self.scores["report_sha256"]
        self.scores["report_sha256"] = digest(self.scores)
        with self.assertRaisesRegex(ValueError, "traces disagree with the quote miss report"):
            attribution.evaluate(self.directory, self.lock, self.pin, self.ledger, self.scores)

    def test_joint_removals_and_overlapping_individual_rescues(self):
        preceding = [{"symbol": "BBB", "arrival_ns": 1_000}, {"symbol": "CCC", "arrival_ns": 1_000}]
        for deadline, rescued, minimal in [
            (1_600, False, [["BBB", "CCC"]]),
            (1_700, True, [["BBB"], ["CCC"]]),
        ]:
            effects, sets = attribution.removal_effects(1_000, preceding, "DDD", 1_000, 300, 1_900, 1_300, deadline)
            self.assertEqual(effects, {stock: {"finish_ns": 1_600, "advance_ns": 300, "rescued": rescued}
                                       for stock in ("BBB", "CCC")})
            self.assertEqual(sets, minimal)


if __name__ == "__main__":
    EXECUTABLE = Path(sys.argv.pop(1))
    unittest.main()
