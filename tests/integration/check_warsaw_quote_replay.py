"""Replay a generated WSELOB order table through the native quote engine."""

import hashlib
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from stat import S_IMODE
from unittest.mock import patch

import numpy as np

from check_warsaw_owner_maps import write_stock
import warsaw_quote_replay as replay


DAY = date(2017, 1, 16)
INSTRUMENT = 42
FIELDS = [("symbol_idx", "<i8"), ("time", "<i8"), ("action_type", "S1"), ("order_date", "<i8"),
          ("order_id", "<i8"), ("side", "i1"), ("price", "<i8"), ("price_level", "i1"), ("volume", "<i8")]


def fixture():
    begin = replay.window_ns(DAY, replay.WINDOW_START)
    end = replay.window_ns(DAY, replay.WINDOW_END)
    # The same order ID on different order dates identifies two live orders.
    rows = [
        (-20, "F", -1, -1, -1, 0, 2, 0),
        (-10, "Y", 100, 7, 1, 10_000, 2, 10),
        (-10, "Y", 101, 7, 5, 11_000, 2, 10),
        (0, "M", 100, 7, -1, -1, -1, 8),
        (10, "A", 101, 8, 1, 1010, 1, 10),
        (10, "A", 101, 9, 1, 102, 0, 10),
        (10, "M", 100, 7, 1, -1, -1, 7),
        (15, "A", 101, 10, 2, 10_900, 2, 10),
        (15, "D", 101, 10, -1, -1, -1, -1),
        (20, "M", 101, 7, 2, 10_900, 2, -1),
        (30, "A", 101, 11, 1, 0, 2, 1),
        (31, "D", 101, 11, -1, -1, -1, -1),
        (32, "D", 101, 9, -1, -1, -1, -1),
        (33, "A", 101, 12, 2, 10_100, 2, 1),
        (34, "D", 101, 12, -1, -1, -1, -1),
        (35, "M", 101, 8, -1, 10_300, 2, -1),
        (36, "F", -1, -1, -1, 0, 2, 0),
        (37, "Y", 101, 7, 1, 10_000, 2, 10),
        (37, "Y", 100, 7, 2, 11_000, 2, 10),
        (38, "Y", 100, 7, -1, 10_900, 2, -1),
        (39, "A", 101, 8, 1, 10_200, 2, 3),
        (end - begin, "M", 101, 8, 1, 10_100, 2, -1),
    ]
    return np.array([(INSTRUMENT, begin + offset, *fields) for offset, *fields in rows], dtype=FIELDS)


class WarsawQuoteReplayTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.output = self.directory / "quotes.tsv"

    def run_rows(self, rows, output, *, expected_hash=None):
        _, sha256 = write_stock(self.directory, "TEST", {DAY: rows})
        with patch.object(replay, "ORDER_FILES", {"TEST": (INSTRUMENT, expected_hash or sha256)}):
            replay.replay(EXECUTABLE, self.directory, [DAY], output)

    def test_versions_boundaries_and_determinism(self):
        rows = fixture()
        self.run_rows(rows, self.output)
        content = self.output.read_bytes()
        self.assertEqual(S_IMODE(self.output.stat().st_mode), 0o600)
        lines = content.decode("ascii").splitlines()
        self.assertEqual(lines[0], "ticktangle_warsaw_quote_ledger\t1")
        self.assertEqual(lines[-1], "ledger_sha256\t" + hashlib.sha256(content[:content.rindex(b"ledger_sha256")]).hexdigest())
        self.assertIn("totals\t22\t17\t2\t4", lines)
        self.assertIn("exclusion\tbook_reset\t1", lines)
        versions = [line.split("\t")[1:] for line in lines if line.startswith("version\t")]
        begin = replay.window_ns(DAY, replay.WINDOW_START)
        self.assertEqual(versions, [
            ["7", str(begin + 10), "1020000", "1100000", "10", str(begin + 20), "10", "-"],
            ["10", str(begin + 20), "1020000", "1090000", "-", "-", "-", "zero_price"],
            ["13", str(begin + 32), "1010000", "1090000", "-", "-", "-", "locked_or_crossed"],
            ["16", str(begin + 35), "1030000", "1090000", "-", "-", "-", "book_reset"],
            ["20", str(begin + 38), "1000000", "1090000", "21", str(begin + 39), "1", "-"],
            ["21", str(begin + 39), "1020000", "1090000", "-", "-", "-", "window_end"],
        ])
        duplicate = self.directory / "repeat.tsv"
        # Reuse the same archived bytes, including the file identity in the ledger.
        path = self.directory / "TEST_lob_2017_zlib.h5"
        sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
        with patch.object(replay, "ORDER_FILES", {"TEST": (INSTRUMENT, sha256)}):
            replay.replay(EXECUTABLE, self.directory, [DAY], duplicate)
        self.assertEqual(duplicate.read_bytes(), content)
        with self.assertRaises(FileExistsError):
            self.run_rows(rows, self.output)
        self.assertEqual(self.output.read_bytes(), content)

    def test_bad_input_never_publishes_a_partial_ledger(self):
        rows = fixture()
        with self.assertRaisesRegex(ValueError, "SHA-256 does not match"):
            self.run_rows(rows, self.output, expected_hash="0" * 64)
        self.assertFalse(self.output.exists())
        with self.assertRaisesRegex(ValueError, "do not cover the analysis window"):
            self.run_rows(rows[:-1], self.output)
        self.assertFalse(self.output.exists())
        rows["order_id"][-1] = 888
        with self.assertRaisesRegex(ValueError, "source row 22.*live order identity"):
            self.run_rows(rows, self.output)
        self.assertFalse(self.output.exists())
        rows["time"][-1] = rows["time"][-2] - 1
        with self.assertRaisesRegex(ValueError, "out of source order"):
            self.run_rows(rows, self.output)
        self.assertFalse(self.output.exists())


if __name__ == "__main__":
    EXECUTABLE = Path(sys.argv.pop(1))
    unittest.main()
