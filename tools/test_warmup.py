"""Reference clocks and negative tests for doubled native prefix measurements."""
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import warmup as w


class PrefixTests(unittest.TestCase):
    def test_edge(self):
        self.assertEqual(w.boundary([(2,5),(5,9),(10,10),(10,11),(12,13)], 10, 1),
                         dict(jobs=5, margin_ns=-3, unfinished=[1,2,3], unissued=1))
        self.assertEqual(w.boundary([(5,10)], 10, 0)['unfinished'], [0,0,0])
        with self.assertRaises(ValueError):
            w.boundary([],10,1)

    def test_models(self):
        for name in w.CASES:
            _,jobs = w.fixture(name)
            for arm, counts in enumerate(((66,18),(42,42))):
                expected = [300*n-1 for n in counts] if name=='edge' else [0,0]
                for start in (0,4000000,6000000):
                    self.assertEqual(w.model([j for j in jobs if j[2]>=start],arm),expected)

    def test_pairing(self):
        plan = list(w.order())
        self.assertEqual(len(plan),44)
        for arm in (0,1):
            first = [length for pair,a,pos,length in plan if pair and a==arm and not pos]
            self.assertEqual(sorted(first),[0]*5+[1]*5)
            for pair in range(11):
                self.assertEqual(sorted(l for p,a,_,l in plan if p==pair and a==arm),[0,1])

    def test_logs(self):
        _,jobs = w.fixture('aligned')
        selected = [j for j in jobs if j[2]>=6000000]
        lines = ['prefix,0,0,0,0,0','trial,0,0,0,1,0,1,ok,1,6048,6048,6048,6048,18000000,6048,672,6000000,']
        for i,(key,loc,t) in enumerate(selected):
            due = t-6000000
            lines.append(f'probe,{i},{key},{int(loc>2)},{due},{due},{due},{due},{due}')
        def analyze(rows):
            with patch.object(w,'order',return_value=[(0,0,0,0)]):
                return w.analyze(io.StringIO('\n'.join(rows)+'\n'),jobs,42)[0]
        result = analyze(lines)
        self.assertEqual([r['jobs'] for r in result['workers']], [528,144])
        self.assertEqual(result['workers'][0]['margin_ns'],250000)
        for i,field,value in [(0,2,'1'),(1,1,'1'),(1,3,'1'),(1,7,'unknown'),(1,9,'3'),
                              (1,15,'0'),(1,16,'1'),(2,2,'1952'),(2,3,'1'),(2,4,'1'),
                              (2,5,'-1'),(2,8,'1'),(3,6,'01'),(3,7,'9'),(674,8,'0')]:
            fields = lines[i].split(',')
            fields[field] = value
            with self.subTest(i=i,field=field),self.assertRaises(ValueError):
                analyze(lines[:i]+[','.join(fields)]+lines[i+1:])
        for wrong in (lines[:-1], lines+lines[:1]):
            with self.assertRaises(ValueError):
                analyze(wrong)
        failure = [lines[0],'trial,0,0,0,1,0,1,ring_full,0,6048,2,1,1,9,2,672,6000000,1',
                   lines[2],lines[3][:-3]+',']
        self.assertIsNone(analyze(failure)['workers'])
        with self.assertRaises(ValueError):
            analyze(failure[:3]+[lines[3]])

    def test_failed_launch(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp).resolve()
            for exe in ('native_probe_matrix','native_clock_probe'):
                (base/exe).write_text(exe)
            with patch.object(w.Runner,'command',side_effect=OSError('failed write')) as call:
                with self.assertRaisesRegex(ValueError,'failed prefix launches'):
                    w.run(base,base/'attempt')
            self.assertEqual(call.call_count,6)
            self.assertTrue((base/'attempt/failures.json').exists())
            self.assertFalse((base/'attempt/receipt.json').exists())
