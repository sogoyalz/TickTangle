"""Check the comparison arithmetic and prevent accidental workload substitutions."""
import unittest

from probe_comparison import compare, ORDER, native_repeat


def example():
    def report(name, schedule):
        return dict(plan=dict(schedule=schedule, inputs={'native_probe_matrix': name[0], 'replay_rows':'shared'}),
                    trials=[dict(pair=1,position=0,arm=0,paced=0,null=0,stride=1)],
                    files={'timings.csv':name+schedule,'reference.tsv':'reference'},
                    gates={str(a)+'/'+str(n):dict(median_capacity={'0':100,'16':90,'1':50 if name[0]=='A' else 60})
                           for a in range(2) for n in range(2)})
    return {name:{s:report(name,s) for s in native_repeat.NAMES} for name in ORDER}


class ComparisonTests(unittest.TestCase):
    def test_capacity(self):
        result = compare(example())
        self.assertFalse(result['transfer_qualified'])
        self.assertEqual(len(result['rows']),16)
        self.assertEqual(result['capacity_summary']['0']['median'],0)
        self.assertAlmostEqual(result['capacity_summary']['1']['median'],.2)
        self.assertEqual(result['capacity_summary']['1']['higher'],16)

    def test_failed_cell_withholds_aggregate(self):
        runs = example()
        runs['A2']['aligned']['gates']['0/1'] = {'reason':'incomplete trial','qualified':False}
        result = compare(runs)
        self.assertEqual(result['capacity_summary'],{})
        self.assertEqual(sum(r['change'] is None for r in result['rows']),1)

    def test_rejected_variations(self):
        for alter in (lambda r:r['plan']['inputs'].update(replay_rows='other'),
                      lambda r:r['plan']['inputs'].update(native_probe_matrix='other'),
                      lambda r:r['trials'][0].update(arm=1),
                      lambda r:r['files'].update({'reference.tsv':'other'}),
                      lambda r:r['files'].update({'timings.csv':'A1aligned'}),
                      lambda r:r['gates'].pop('0/0')):
            runs = example()
            alter(runs['B2']['aligned'])
            with self.assertRaises(ValueError):
                compare(runs)
