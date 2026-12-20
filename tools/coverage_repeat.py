"""Compare independently reconciled coverage runs without merging their hits."""
import argparse
import json
from pathlib import Path


def compare(left, right):
    if left.resolve() == right.resolve():
        raise ValueError('Two different runs required')
    reports = []
    for folder in (left,right):
        if json.loads((folder/'differences.json').read_text()) != []:
            raise ValueError('Coverage counter disagreement')
        reports.append(json.loads((folder/'review.json').read_text()))
    a,b = reports
    if a['raw_profiles'] == b['raw_profiles']:
        raise ValueError('Duplicate raw profile set')
    for key in ('checker_sha256','counter_shape','ignored','reconciled_counters'):
        if a[key] != b[key]:
            raise ValueError('Inconsistent coverage scope')
    if a['programs'].keys() != b['programs'].keys():
        raise ValueError('Different program set')
    for metric in ('lines','branches','regions','instantiations'):
        for x,y in [(a,b)] + [(a['programs'][k],b['programs'][k]) for k in a['programs']]:
            if x[metric]['count'] != y[metric]['count']:
                raise ValueError('Coverage denominator changed')
    return [{k:r[k] for k in ('lines','branches','regions','combined_diagnostics')} for r in reports]


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('first',type=Path)
    parser.add_argument('second',type=Path)
    args=parser.parse_args()
    print(json.dumps(compare(args.first,args.second),indent=2))
