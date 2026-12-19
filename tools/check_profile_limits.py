"""Exercise trusted 64-bit replay profilers at their input and output boundaries."""
import argparse
import json
from pathlib import Path
import subprocess

from offline_review import require
from replay_cost import check, unique

MAX_JOBS = 1 << 20


def exercise(exe):
    # Use the ordinal rule directly rather than the driver's quotient formula.
    sampled = sum((i + 1 + i // 31) % 16 == 0 for i in range(MAX_JOBS))
    for stride, count in [(0, 0), (16, sampled), (1, MAX_JOBS)]:
        for null in (0, 1):
            args = [exe, str(MAX_JOBS), str(stride), str(null)]
            row = json.loads(subprocess.check_output(args), object_pairs_hook=unique)
            check(row, [1, MAX_JOBS, stride, null, 'current'])
            require(row['probes'] == count and row['worker_bytes'] == 16*count and
                    row['output_bytes'] == 56*count, 'unexpected probe storage on 64-bit build')
            require(row['lookup_bytes'] == (MAX_JOBS//4 if stride == 16 else 0),
                    'unexpected sample lookup size')
            # A read-only fd exercises the final flush even without /dev/full.
            with open(__file__, 'rb') as read_only:
                proc = subprocess.run([exe, '256', str(stride), str(null)],
                                      stdout=read_only, stderr=subprocess.PIPE)
            require(proc.returncode == 1 and b'failed profile write' in proc.stderr,
                    'profiler did not report output failure')
    for size in [str(MAX_JOBS+8), str(1 << 64), '-1', str(MAX_JOBS)+'x']:
        proc = subprocess.run([exe, size, '1', '0'], capture_output=True)
        require(proc.returncode == 1 and not proc.stdout and proc.stderr,
                'malformed profile arguments produced output or no diagnostic')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('build', type=Path, nargs='+')
    args = parser.parse_args()
    for build in args.build:
        exercise(build.absolute()/'replay_profile')
        print(f'{build} passed six maximum workloads, six failed writes and four invalid sizes')
