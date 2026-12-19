import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import decimal_rehearsal as demo
import inspect_sample as reader
import merge_samples as merge


class DecimalReplay(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def test_orders_and_fifo(self):
        result = self.base/"check"
        pin = demo.rehearse(result)
        raw = (result/"verified.json").read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),pin)
        for name,expected in json.loads(raw)["outputs"].items():
            self.assertEqual(hashlib.sha256((result/name).read_bytes()).hexdigest(),expected)
        with self.assertRaises(FileExistsError):
            demo.rehearse(result)
        self.assertEqual(raw,(result/"verified.json").read_bytes())

    def test_between_pass_swap(self):
        root = self.base/"csv"
        demo.generated(root,False)
        book = next(root.glob("MSFT*orderbook*"))
        original = book.read_bytes()
        inspect = merge.inspect_directory
        for fn,args in ((merge.compare_orders,(root,False)),(merge.compare_queue_runs,(root,False,300))):
            book.write_bytes(original)
            def change(*a,**kw):
                result = inspect(*a,**kw)
                # This edit preserves event counts, masks, timestamps and version totals.
                book.write_bytes(original.replace(b"130,10,",b"131,10,"))
                return result
            with patch.object(merge,"inspect_directory",side_effect=change):
                with self.assertRaisesRegex(ValueError,"source bytes"):
                    fn(*args)

    def test_changed_after_read_and_mixed_newlines(self):
        root = self.base/"csv"
        demo.generated(root,False)
        message = next(root.glob("AMZN*message*"))
        book = next(root.glob("AMZN*orderbook*"))
        def run():
            return subprocess.run([sys.executable,"-B",reader.__file__,message,book],
                                  text=True,capture_output=True,timeout=30)
        result = run()
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(json.loads(result.stdout)["sha256"]["message"],reader.sha256(message))
        digest = hashlib.sha256(message.read_bytes())
        message.write_bytes(message.read_bytes().replace(b"\r\n",b"\n"))
        with self.assertRaisesRegex(ValueError,"changed during inspection"):
            reader.verify_sources({"m":message},{"m":digest})
        book.write_bytes(book.read_bytes()+b"\n")
        result = run()
        self.assertEqual(result.returncode,1)
        self.assertFalse(result.stdout)

    def test_precision_and_boundaries(self):
        for t in ("34200.0000000001","34200.123456789000","1e-8","86400","-1"):
            with self.assertRaises(ValueError):
                reader.timestamp_ticks(t,9)
        with self.assertRaises(ValueError):
            reader.timestamp_ticks("34200.0000000000001",12)
        self.assertEqual(reader.timestamp_ticks("86399.999999999999",12),86400*10**12-1)
        def snapshots(times):
            return list(reader.paired_snapshots([[t,"1","1","1","1","1"] for t in times],
                        [["2","1","1","1"]]*len(times),1,picosecond_literals=True))
        rows = snapshots(["34199.999999999999","34200","57599.999999999999","57600"])
        self.assertEqual([r.mask for r in rows],["outside_regular_hours","valid_snapshot",
                                                "valid_snapshot","outside_regular_hours"])
        with self.assertRaisesRegex(ValueError,"inversion"):
            snapshots(["34200.000000000002","34200.000000000001"])
