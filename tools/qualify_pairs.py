"""Require complete development CSVs before interpreting any pair."""
import argparse
from collections import Counter
import csv
from pathlib import Path

HEADER = ('window,pair,position,placement,status,planned,published,completed,state_matches,'
          'lag_rows,failed_job_index,p99_lag_ns,p50_routing_ns,p50_service_ns,p99_total_ns').split(',')


def qualify(source):
    reader = csv.DictReader(source, strict=True)
    if reader.fieldnames != HEADER:
        raise ValueError('Unexpected trial schema')
    rows = list(reader)
    if len(rows) != 44:
        raise ValueError('Expected 44 attempts including warm-ups')
    failures = Counter(r['status'] for r in rows if r['status'] != 'ok')
    if failures:
        raise ValueError(f'{sum(failures.values())} invalid trials, including {failures["ring_full"]} ring-full trials. Withhold comparison.')
    for w, window in enumerate(('aligned', 'staggered')):
        first = []
        for pair in range(11):
            i = 22*w + 2*pair
            a, b = rows[i:i+2]
            if {a['placement'], b['placement']} != {'A','B'} or (not pair and a['placement'] != 'A'):
                raise ValueError('Invalid placement pair')
            if pair:
                first.append(a['placement'])
            for pos, row in enumerate((a,b),1):
                if None in row or list(row.values())[:3] != [window,str(pair),str(pos)]:
                    raise ValueError('Incorrect trial order')
                if list(row.values())[5:11] != ['2592','2592','2592','1','2304','']:
                    raise ValueError('Incomplete or inconsistent trial')
                if not all(v and v.isascii() and v.isdecimal() and int(v)<2**64
                           for v in list(row.values())[11:]):
                    raise ValueError('Missing or invalid timing')
        if first.count('A') != 5:
            raise ValueError('Unbalanced assignment order')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('csv', type=Path)
    args = parser.parse_args()
    try:
        with args.csv.open(newline='') as stream:
            qualify(stream)
    except (ValueError, csv.Error, OSError) as exc:
        parser.exit(1, str(exc)+'\n')
    print('44 complete development trials. Hardware transfer remains unqualified.')
