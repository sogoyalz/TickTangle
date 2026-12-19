"""Synthetic clock partitions, validator failure modes and failed-attempt retention."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import replay_cost as cost


class CostChecks(unittest.TestCase):
    def test_plan(self):
        singles=list(cost.order(False))
        paired=list(cost.order(True))
        self.assertEqual(len(singles),72)
        self.assertEqual(len(paired),144)
        self.assertEqual(paired,list(cost.order(True)))
        for i,case in enumerate(singles):
            left,right=paired[2*i:2*i+2]
            self.assertEqual(left[:-1],case[:-1])
            self.assertEqual(right[:-1],case[:-1])
            self.assertEqual({left[-1],right[-1]},{'current','baseline'})

    def test_readings(self):
        case=[1,64,16,0,'current']
        row=dict(jobs=64,stride=16,null=0,probes=2,wall_ns=1000030,setup_ns=4,lead_ns=1000000,
                 run_and_join_ns=10,drain_ns=9,collect_ns=5,audit_ns=6,lookup_bytes=16,
                 index_bytes=16,worker_bytes=32,output_bytes=112,peak_bytes=None)
        cost.check(row,case)
        for edit in [dict(probes=1),dict(null=False),dict(wall_ns=1000024),dict(drain_ns=11),
                     dict(peak_bytes=-1),dict(lookup_bytes=0),dict(audit_ns=1.5),dict(extra=0)]:
            with self.assertRaises(ValueError):
                cost.check({**row,**edit},case)
        with self.assertRaises(ValueError):
            cost.unique([('jobs',64),('jobs',64)])

    def test_mismatched_driver(self):
        with tempfile.TemporaryDirectory() as root:
            base=Path(root).resolve()
            runner=cost.Runner(base/'run')
            log=runner.folder/'logs/trial-000.log'
            log.write_text('{}')
            start=dict(step='trial-000',command=['/other/replay_profile','64','1','0'],overrides={})
            end=dict(status='complete',exit=0,sha256=cost.checksum(log))
            log.with_suffix('.jsonl').write_text(''.join(cost.json.dumps(r)+'\n' for r in (start,end)))
            with self.assertRaisesRegex(ValueError,'altered trial'):
                cost.collect(runner.folder,dict(sequence=[[1,64,1,0,'current']]),{'current':base})

    def test_failed_attempts(self):
        with tempfile.TemporaryDirectory() as root:
            base=Path(root).resolve()
            (base/'replay_profile').write_text('never executed')
            out=base/'run'
            with patch.object(cost.Runner,'command',side_effect=ValueError('failed')) as call:
                with self.assertRaisesRegex(ValueError,'incomplete profile'):
                    cost.run(out,{'current':base})
                self.assertEqual(call.call_count,72)
            self.assertTrue((out/'failures.json').exists())
            self.assertFalse((out/'receipt.json').exists())
            self.assertFalse((out/'report.json').exists())
