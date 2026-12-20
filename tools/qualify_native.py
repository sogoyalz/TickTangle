"""Retain both synthetic benchmark attempts. Fail closed before any comparison."""
import argparse
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import numpy as np

from qualify_pairs import qualify

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'pilot'))
from calibration_order import checked, plan


def assess(exe, raw):
    if exe.name == 'native_development_pairs':
        qualify(io.StringIO(raw.decode('ascii')))
        return {'eligible': True}
    _, observations = checked(raw, plan(exe), 'original')
    return {'observations': observations,
            'eligible': len(observations) == 4 and all(
                r['status'] == 'within' and r['minimum_cost'] > 0 for r in observations)}


def run(build, out):
    out.mkdir(mode=0o700)
    results = {}
    for name in ('native_development_pairs', 'native_timing'):
        exe = build / name
        record = results[name] = {'eligible': False}
        data = out / (name + '.csv')
        try:
            record['binary_sha256'] = hashlib.sha256(exe.read_bytes()).hexdigest()
            with data.open('xb') as stdout, (out/(name+'.stderr')).open('xb') as stderr:
                trial = subprocess.run([exe], stdout=stdout, stderr=stderr, timeout=180)
            record['exit'] = trial.returncode
            trial.check_returncode()
            outcome = assess(exe, data.read_bytes())
            if hashlib.sha256(exe.read_bytes()).hexdigest() != record['binary_sha256']:
                raise ValueError('Executable changed')
            record.update(outcome)
        except (OSError, ValueError, csv.Error, ArithmeticError, subprocess.SubprocessError,
                AssertionError, np.linalg.LinAlgError) as error:
            record['failure'] = str(error)
        finally:
            if data.is_file():
                record['csv_sha256'] = hashlib.sha256(data.read_bytes()).hexdigest()
            (out/(name+'.json')).write_text(json.dumps(record,allow_nan=False,indent=2))
    return all(r['eligible'] for r in results.values())


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('build', type=Path)
    parser.add_argument('out', type=Path)
    args = parser.parse_args()
    if not run(args.build.resolve(), args.out):
        parser.exit(1, 'Withhold comparison. See retained launch records.\n')
    print('Synthetic checks passed. Hardware and empirical market costs remain unqualified.')
