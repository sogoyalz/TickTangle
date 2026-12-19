"""Hand checks for half-open phases and pinned comparison constraints."""
from pathlib import Path
import unittest
from unittest.mock import patch
import boundary_review as timeline


class BoundaryTest(unittest.TestCase):
    def test_six_stages_and_equalities(self):
        job = [-10,-5,-3,0,5]
        for i,t in enumerate([-11,-10,-5,-3,0,5]):
            actual = timeline.counts([job],t)
            self.assertEqual(actual,[int(i==k) for k in range(6)])
        self.assertEqual(timeline.counts([[0]*5],0),[0,0,0,0,0,1])

    def test_clock_band(self):
        rows=[[-6,-5,-4,-3,-1],[-6,-4,-2,-1,0],[-6,-1,0,0,2],[-6,1,3,4,7]]
        original=dict(jobs=4,unissued=1,unfinished=[1,2,4],margin_ns=-7)
        self.assertEqual(timeline.check_worker(rows,original,2), [0,1,0,0,1,2])
        for change in [dict(jobs=5),dict(unissued=0),dict(unfinished=[1,2,3]),dict(margin_ns=7)]:
            with self.assertRaises(ValueError):
                timeline.check_worker(rows,dict(original,**change),2)
        with self.assertRaisesRegex(ValueError,'overlap'):
            timeline.check_worker(rows[:3]+[[-6,1,1,1,7]],original,2)
        with self.assertRaises(ValueError):
            timeline.counts([[0,1,0,3,4]],0)

    def test_invalid_kept_without_projection(self):
        group=dict(trials=[dict(prefix_ms=2,status='ring_full')])
        header=b'trial,0,0,0,1,0,1,ring_full,0,6048,1,0,0,10,1,672,6000000,0\n'
        raw=b'prefix,0,0,0,0,0\n'+header+b'probe,0,1951,0,0,0,1,,\n'
        self.assertEqual(timeline.project(raw,group,[]),[None])
        with self.assertRaises(ValueError):
            timeline.project(raw+b'extra\n',group,[])

    def test_reject_duplicate_reference(self):
        base=Path('first')
        with patch.object(timeline,'source',return_value={'streams':dict(aligned='a')}):
            for ref in [(base,'second'),(Path('second'),'first'),(Path('second'),'second')]:
                with self.assertRaisesRegex(ValueError,'duplicate'):
                    timeline.render(Path('build'),base,'first',ref)
