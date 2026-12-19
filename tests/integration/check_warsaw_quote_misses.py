"""Check Warsaw quote scoring with real ledger generation on synthetic archives."""

import hashlib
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
from check_warsaw_quote_replay import FIELDS
from lock_maps import digest, write_lock
import warsaw_held_out as held_out
import warsaw_interference as interference
import warsaw_owner_maps as warsaw
import warsaw_quote_misses as scoring
import warsaw_quote_replay as replay

TRAIN = date(2017, 1, 13)
DAY = date(2017, 1, 16)


def order_rows(instrument):
    start = replay.window_ns(DAY, replay.WINDOW_START)
    end = replay.window_ns(DAY, replay.WINDOW_END)
    rows = [
        (-3_000, "F", -1, -1, -1, 0, 2, 0),
        (-2_000, "Y", 100, 1, 1, 10_000, 2, 10),
        (-1_000, "Y", 100, 2, 2, 11_000, 2, 10),
        (0, "M", 100, 1, 1, -1, -1, 5),
        (10_000, "M", 100, 1, 1, 10_100, 2, -1),
        (10_500, "M", 100, 1, 1, 10_200, 2, -1),
        (10_800, "M", 100, 1, 1, 10_300, 2, -1),
        (11_300, "M", 100, 1, 1, 10_400, 2, -1),
        (end - start, "D", 100, 2, 2, -1, -1, -1),
    ]
    return np.array([(instrument, start + offset, *row) for offset, *row in rows], dtype=FIELDS)


class WarsawQuoteMissesTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        sources = {}
        for instrument, symbol in enumerate(("AAA", "DDD"), 1):
            _, file_hash = write_stock(self.directory, symbol, {
                TRAIN: records(TRAIN, instrument, "FA"), DAY: order_rows(instrument),
            })
            sources[symbol] = (instrument, file_hash)
        for module in (warsaw, held_out, replay, scoring):
            patcher = patch.object(module, "ORDER_FILES", sources)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.lock = warsaw.fit_warsaw_maps(self.directory, [TRAIN])
        self.pin = self.lock["lock_sha256"]
        self.ledger = self.directory / "quotes.tsv"
        replay.replay(EXECUTABLE, self.directory, [DAY], self.ledger)

    def test_interference_fit_is_training_only(self):
        with self.assertRaisesRegex(ValueError, "training dates"):
            interference.fit(self.directory, self.lock, self.pin, self.ledger)
        lock = warsaw.fit_warsaw_maps(self.directory, [DAY])
        pin = lock["lock_sha256"]
        with self.assertRaisesRegex(ValueError, "recorded digest"):
            interference.fit(self.directory, lock, self.pin, self.ledger)
        result = interference.fit(self.directory, lock, pin, self.ledger)
        self.assertEqual(result["baseline_lock_sha256"], pin)
        self.assertGreater(result["fits"]["1"]["recoverable"], 0)
        split = result["fits"]["2"]
        self.assertEqual(split["recoverable"], 0)
        self.assertEqual(split["maps"]["interference"], {"AAA": 0, "DDD": 1})
        self.assertEqual(split["owner_sha256"]["interference"], digest(split["maps"]["interference"]))
        lock_path, pin_path, output = (self.directory / name for name in ("fit.json", "pin", "owners.json"))
        write_lock(lock_path, lock, private=True)
        pin_path.write_text(pin, encoding="ascii")
        args = ["fit", "--data", str(self.directory), "--ledger", str(self.ledger),
                "--lock", str(lock_path), "--lock-pin", str(pin_path), "--output", str(output)]
        with patch.object(sys, "argv", args):
            interference.main()
        self.assertEqual(S_IMODE(output.stat().st_mode), 0o600)
        self.assertEqual(json.loads(output.read_bytes()), result)
        self.assertEqual(result.pop("lock_sha256"), digest(result))

    def test_interference_partition_search_and_ties(self):
        symbols = "ABCDE"
        self.assertEqual([len(list(interference.partitions(symbols, w))) for w in (1, 2, 4)], [1, 15, 10])
        choices = list(interference.partitions("ABC", 2))
        scores = {g: {"recoverable": 0, "added_ns": 0} for groups in choices for g in groups}
        counts = {"A": 8, "B": 3, "C": 1}

        def owners():
            return interference.choose(choices, scores, counts)["maps"]["interference"]

        self.assertEqual(owners(), {"A": 0, "B": 1, "C": 1})
        scores[("B", "C")]["added_ns"] = 1
        self.assertEqual(owners(), {"A": 0, "B": 1, "C": 0})
        scores[("A", "C")]["recoverable"] = 1
        scores[("A", "B")]["recoverable"] = 1
        self.assertEqual(owners(), {"A": 0, "B": 1, "C": 1})

    def test_join_and_miss_classes(self):
        lock_path, pin_path, output = (self.directory / name for name in ("lock.json", "lock.pin", "report.json"))
        write_lock(lock_path, self.lock, private=True)
        pin_path.write_text(self.pin + "\n", encoding="ascii")
        arguments = ["warsaw_quote_misses", "--data", str(self.directory), "--lock", str(lock_path),
                     "--lock-pin", str(pin_path), "--ledger", str(self.ledger), "--output", str(output)]
        with patch.object(sys, "argv", arguments):
            scoring.main()
        report = json.loads(output.read_bytes())
        self.assertEqual(S_IMODE(output.stat().st_mode), 0o600)
        self.assertEqual(report.pop("report_sha256"), digest(report))
        daily = report["sessions"][DAY.isoformat()]
        self.assertEqual(daily["jobs"], 16)
        self.assertEqual(daily["censor_reasons"], {"AAA": {"window_end": 1}, "DDD": {"window_end": 1}})
        self.assertEqual(daily["comparisons"], report["pooled"])
        for tie, leading in (("symbol_ascending", "AAA"), ("symbol_descending", "DDD")):
            costs = daily["comparisons"][tie]
            self.assertEqual(set(costs), {str(cost) for cost in held_out.COST_GRID_NS})
            primary = costs["300"]["2"]
            self.assertEqual(primary["total"]["eligible"], 6)
            self.assertEqual(primary["total"]["censored"], 2)
            self.assertEqual(primary["total"]["intrinsic"], 2)
            self.assertEqual(primary["total"]["cpu_expired"], 2)
            self.assertEqual(primary["total"]["hash_expired"], 5)
            self.assertEqual(primary["total"]["hash_isolation_recoverable"], 3)
            self.assertEqual(primary["total"]["rescues"], 3)
            self.assertEqual(primary["total"]["new_harms"], 0)
            self.assertEqual(primary["symbols"][leading]["hash_isolation_recoverable"], 1)
            self.assertEqual(costs["300"]["1"]["total"]["cpu_expired"], costs["300"]["1"]["total"]["hash_expired"])
            self.assertEqual(costs["50"]["2"]["total"]["hash_expired"], 0)
            self.assertEqual(costs["1000"]["2"]["total"]["intrinsic"], 6)

    def test_exact_deadline_new_harms_and_empty_exposure(self):
        deadline = np.array([30, 30, 30, 30])
        isolated = np.array([30, 20, 20, 20])
        cpu = np.array([35, 30, 20, 25])
        stable_hash = np.array([35, 20, 30, 25])
        counts = scoring.classify(deadline, isolated, cpu, stable_hash, 2)
        self.assertEqual((counts["intrinsic"], counts["rescues"], counts["new_harms"]), (1, 1, 1))
        self.assertEqual((counts["cpu_expired"], counts["hash_expired"]), (2, 2))
        empty = np.array([], dtype=np.int64)
        self.assertIsNone(scoring.with_rates(scoring.classify(empty, empty, empty, empty, 2))[
            "paired_improvement_per_10000"])

    def test_rejects_digest_correct_impossible_ledger(self):
        body = self.ledger.read_bytes().split(b"ledger_sha256\t")[0]
        for old,new in [(b"\t1020000\t1100000",b"\t1010000\t1100000"),
                        (b"exclusion\twindow_end\t1",b"exclusion\twindow_end\t2"),
                        (b"action\tF\t1",b"action\tF\t+1"),
                        (b"action\tF\t1",b"action\tF\t01"),
                        (b"action\tF\t1",b"action\tF\t9223372036854775808")]:
            with self.subTest(new=new):
                data = body.replace(old,new,1)
                self.assertNotEqual(data,body)
                self.ledger.write_bytes(data+b"ledger_sha256\t"+hashlib.sha256(data).hexdigest().encode()+b"\n")
                with self.assertRaises(ValueError):
                    scoring.read_ledger(self.ledger)

    def test_rejects_tampered_or_unmatched_ledger(self):
        body, footer = self.ledger.read_bytes().rsplit(b"ledger_sha256\t", 1)
        changed = body.replace(b"version\t5\t", b"version\t4\t", 1)
        self.assertNotEqual(changed, body)
        self.ledger.write_bytes(changed + b"ledger_sha256\t" + footer)
        with self.assertRaisesRegex(ValueError, "invalid replay receipt digest"):
            scoring.evaluate(self.directory, self.lock, self.pin, self.ledger)
        self.ledger.write_bytes(changed + b"ledger_sha256\t" + hashlib.sha256(changed).hexdigest().encode() + b"\n")
        with self.assertRaisesRegex(ValueError, "does not match a final tied archive job"):
            scoring.evaluate(self.directory, self.lock, self.pin, self.ledger)


if __name__ == "__main__":
    EXECUTABLE = Path(sys.argv.pop(1))
    unittest.main()
