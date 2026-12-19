"""Reference pairs for generated profiles, including order and selection errors."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import replay_pairs as pairs


def fixture():
    rows = []
    for block, jobs, stride, null, variant in pairs.cost.order(True):
        probes = {0: 0, 1: jobs, 16: jobs // 31 + int(jobs % 31 >= 16)}[stride]
        current = variant == 'current'
        # A large warmup and mixed signs distinguish the matched estimand from
        # a difference of medians. Wall measurements include the scheduled lead.
        readings = [9999, 125, 120, 130, 135, 140] if current else [100, 110, 200, 120, 130, 140]
        rows.append(dict(block=block, jobs=jobs, stride=stride, null=null, variant=variant,
                         probes=probes, wall_ns=1000000+readings[block], setup_ns=5,
                         lead_ns=1000000, run_and_join_ns=50, drain_ns=45 if current else 37,
                         collect_ns=10, audit_ns=2, peak_bytes=4096,
                         worker_bytes=(16 if current else 24)*probes, output_bytes=56*probes,
                         index_bytes=8*probes if stride==16 else 0,
                         lookup_bytes=jobs//4 if stride==16 else 0))
    return rows


class TestPairs(unittest.TestCase):
    def test_matched_changes(self):
        result = pairs.compare(fixture())
        self.assertEqual(len(result), 12)
        for row in result:
            d = row['changes']
            self.assertEqual(d['wall_ns'], dict(deltas=[15,-80,10,5,0], available=5,
                             minimum=-80, median=5, maximum=15, decreased=1, increased=3))
            self.assertEqual(d['other_ns'], d['wall_ns'])
            self.assertEqual(d['post_drain_ns']['median'], -8)
            self.assertEqual(d['buffer_bytes']['median'], d['worker_bytes']['median'])
            self.assertTrue(all(a!=b for a,b in zip(row['first'],row['first'][1:])))

    def test_peak_incomplete(self):
        rows = fixture()
        next(r for r in rows if r['block']==2)['peak_bytes'] = None
        partial = [r['changes']['peak_bytes'] for r in pairs.compare(rows)
                   if r['changes']['peak_bytes']['available'] < 5]
        self.assertEqual(len(partial), 1)
        self.assertEqual(partial[0]['deltas'], [0,None,0,0,0])
        self.assertIsNone(partial[0]['median'])

    def test_reject_missing_reordered_duplicated_and_bad_warmup(self):
        rows = fixture()
        for edited in [rows[:-1], rows[1::-1]+rows[2:], rows[:1]+rows[:-1],
                       [dict(rows[0],lead_ns=0)]+rows[1:]]:
            with self.assertRaises(ValueError):
                pairs.compare(edited)

    def test_replaced_after_validation(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp).resolve()
            receipt = pairs.io.encode({'report':pairs.io.sha(b'original')})
            (folder/'receipt.json').write_bytes(receipt)
            (folder/'report.json').write_bytes(b'changed')
            with patch.object(pairs.cost,'verify') as verify:
                with self.assertRaisesRegex(ValueError, 'changed profile'):
                    pairs.render(folder, {}, pairs.io.sha(receipt))
                verify.assert_called_once()


if __name__ == '__main__':
    unittest.main()
