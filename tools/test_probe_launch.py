"""Fault injection for the private driver comparison. No real timing measurements."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import probe_comparison as review


class LaunchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.output = self.root/'run'
        self.builds = {key:self.root/key for key in 'AB'}
        for name, build in self.builds.items():
            build.mkdir()
            for binary in review.native_repeat.BINARIES:
                (build/binary).write_text(name if binary == 'native_probe_matrix' else binary)
        self.calls = []

    def record(self, name, *args):
        self.calls.append(name)
        self.assertEqual(args[-2], self.builds[name[0]])
        dest = args[-1]
        self.assertEqual(dest, self.output/name)
        dest.mkdir()
        for schedule in review.native_repeat.NAMES:
            (dest/schedule).mkdir()
            (dest/schedule/'report.json').write_text(name+schedule)

    def test_order_and_pins(self):
        with patch.object(review.Runner, 'command', side_effect=self.record):
            pin = review.launch(self.output, self.builds)
        self.assertEqual(self.calls, ['A1','B1','B2','A2'])
        pins = review.read_pins(self.output,pin)
        self.assertEqual(pins['A1']['aligned'], review.checksum(self.output/'A1/aligned/report.json'))
        with self.assertRaises(FileExistsError):
            review.launch(self.output,self.builds)
        record = self.output/'attempts.log'
        record.write_text(record.read_text().replace('start B1','start A2'))
        for expected in (pin,review.checksum(record)):
            with self.assertRaises(ValueError):
                review.read_pins(self.output,expected)

    def test_incomplete(self):
        def fail(name,*args):
            self.record(name,*args)
            if name=='B1':
                raise ValueError('simulated write failure')
        with patch.object(review.Runner, 'command', side_effect=fail),self.assertRaises(ValueError):
            review.launch(self.output,self.builds)
        self.assertEqual(tuple(self.calls),review.ORDER)
        ledger = self.output/'attempts.log'
        self.assertIn('failed B1',ledger.read_text())
        with self.assertRaises(ValueError):
            review.read_pins(self.output,review.checksum(ledger))

    def test_wrong_clock(self):
        (self.builds['A']/'native_clock_probe').write_text('different')
        with patch.object(review.Runner,'command',side_effect=AssertionError),self.assertRaises(ValueError):
            review.launch(self.output,self.builds)
