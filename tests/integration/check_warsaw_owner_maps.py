"""Exercise the Warsaw fitter using generated HDF5 order files."""

import hashlib
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from stat import S_IMODE
from unittest.mock import patch

import h5py
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python" / "placement"))

import warsaw_owner_maps as warsaw
from lock_maps import digest


DAYS = (date(2017, 1, 9), date(2017, 7, 10))
ORDER_DTYPE = [("time", "<i8"), ("action_type", "S1"), ("symbol_idx", "<i4"), ("order_id", "<i8")]


def records(day, instrument, actions):
    start = warsaw.midnight_ns(day)
    return np.array([(start + index // 2, action, instrument, 0)
                     for index, action in enumerate(actions)], dtype=ORDER_DTYPE)


def write_stock(directory, symbol, sessions):
    path = directory / f"{symbol}_lob_2017_zlib.h5"
    with h5py.File(path, "w") as output:
        for day, rows in sessions.items():
            output.create_dataset(f"d{day:%Y%m%d}/table", data=rows, compression="gzip")
    return path, hashlib.sha256(path.read_bytes()).hexdigest()


class WarsawOwnerMapsTest(unittest.TestCase):
    def test_maps_and_private_cli(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            sources = {}
            for index, (symbol, (instrument, _)) in enumerate(warsaw.ORDER_FILES.items(), start=1):
                _, sha256 = write_stock(directory, symbol, {
                    day: records(day, instrument, "FAYMD" + "A" * index) for day in DAYS
                })
                sources[symbol] = (instrument, sha256)

            first, second = (directory / name for name in ("first.json", "second.json"))
            with patch.object(warsaw, "ORDER_FILES", sources):
                fit = warsaw.fit_warsaw_maps(directory, DAYS)
                for output, dates in ((first, DAYS), (second, reversed(DAYS))):
                    arguments = ["warsaw_owner_maps", "--data", str(directory), "--output", str(output)]
                    for day in dates:
                        arguments += ["--training-date", day.isoformat()]
                    with patch.object(sys, "argv", arguments):
                        warsaw.main()
                with self.assertRaisesRegex(ValueError, "distinct"):
                    warsaw.fit_warsaw_maps(directory, [DAYS[0], DAYS[0]])
            self.assertEqual(first.read_bytes(), second.read_bytes())
            self.assertEqual(S_IMODE(first.stat().st_mode), 0o600)
            with self.assertRaises(FileExistsError):
                warsaw.write_lock(first, {}, private=True)
            self.assertEqual(first.read_bytes(), second.read_bytes())

            self.assertEqual(fit["venue"], "XWAR")
            self.assertEqual(fit["lock_sha256"], digest({key: value for key, value in fit.items()
                                                       if key != "lock_sha256"}))
            for index, symbol in enumerate(sources, start=1):
                count = 2 * (4 + index)
                self.assertEqual(fit["features"][symbol], {"count": count, "work_ns": 300 * count})
            self.assertEqual(fit["fits"]["2"]["maps"]["cpu"],
                             {"PZU": 0, "PKOBP": 1, "PKNORLEN": 1, "PEKAO": 0, "KGHM": 0})
            for workers, entry in fit["fits"].items():
                for symbol, owner in entry["maps"]["hash"].items():
                    prefix = hashlib.sha256(f"1729:XWAR:{symbol}".encode("ascii")).digest()[:8]
                    self.assertEqual(owner, int.from_bytes(prefix, "big") % int(workers))
                for method, mapping in entry["maps"].items():
                    self.assertEqual(set(mapping), set(sources))
                    self.assertTrue(all(0 <= owner < int(workers) for owner in mapping.values()))
                    self.assertEqual(entry["owner_sha256"][method], digest(mapping))
            self.assertEqual(fit["fits"]["1"]["maps"]["cpu"], fit["fits"]["1"]["maps"]["hash"])

    def test_bad_order_tables(self):
        day = DAYS[0]
        valid = records(day, 42, "FAA")
        wrong_symbol = valid.copy()
        wrong_symbol["symbol_idx"][2] = 43
        backwards = valid.copy()
        backwards["time"][1] += 2
        outside = valid.copy()
        outside["time"][-1] = warsaw.midnight_ns(date(2017, 1, 10))
        cases = (
            (records(day, 42, ""), "empty"),
            (records(day, 42, "AA"), "explicit book reset"),
            (records(day, 42, "FQ"), "unsupported Warsaw order action"),
            (records(day, 42, "FF"), "no order updates"),
            (wrong_symbol, "unexpected instrument"),
            (backwards, "outside the Warsaw session date"),
            (outside, "outside the Warsaw session date"),
        )
        with tempfile.TemporaryDirectory() as temporary, patch.object(warsaw, "CHUNK_ROWS", 2):
            directory = Path(temporary)
            for rows, message in cases:
                with self.subTest(message=message):
                    _, sha256 = write_stock(directory, "TEST", {day: rows})
                    with self.assertRaisesRegex(ValueError, message):
                        warsaw.read_stock(directory, "TEST", 42, sha256, [day])

    def test_source_identity_and_missing_date(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            day, absent = DAYS
            _, sha256 = write_stock(directory, "TEST", {day: records(day, 42, "FA")})
            with self.assertRaisesRegex(ValueError, "SHA-256 does not match"):
                warsaw.read_stock(directory, "TEST", 42, "0" * 64, [day])
            with self.assertRaisesRegex(ValueError, absent.isoformat()):
                warsaw.read_stock(directory, "TEST", 42, sha256, [absent])


if __name__ == "__main__":
    unittest.main()
