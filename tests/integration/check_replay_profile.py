"""Check fresh processes, allocation census, CLI boundaries and phase accounting."""
import json
import subprocess
import sys
from itertools import product

exe = sys.argv[1]
for n, stride, empty in product((8, 64, 72, 256, 4088), (0, 16, 1), (0, 1)):
    raw = subprocess.check_output([exe, str(n), str(stride), str(empty)])
    row = json.loads(raw)
    assert (row['jobs'], row['stride'], row['null']) == (n, stride, empty)
    expected = sum((i+1+i//31) % stride == 0 for i in range(n)) if stride else 0
    assert row['probes'] == expected
    assert row['lead_ns'] == 1000000 and 0 < row['drain_ns'] <= row['run_and_join_ns']
    assert sum(row[k] for k in ('setup_ns','lead_ns','run_and_join_ns','collect_ns','audit_ns')) <= row['wall_ns']
    assert row['peak_bytes'] is None or row['peak_bytes'] > 0
    assert row['worker_bytes'] == 16 * expected
    assert bool(row['output_bytes']) == bool(expected)
    assert bool(row['index_bytes']) == bool(stride == 16 and expected)
    assert bool(row['lookup_bytes']) == (stride == 16)
    if stride == 16:
        assert row['lookup_bytes'] <= 16 * ((n+63)//64)
for args in ([], ['8','1'], ['0','1','0'], ['1048584','0','0'], ['9','1','0'],
             ['64','16x','0'], ['8','2','0'], ['8','1','2'], ['-8','0','0']):
    result = subprocess.run([exe, *args], capture_output=True)
    assert result.returncode and not result.stdout and result.stderr
print('30 valid profiles and 9 rejected argument lists checked')

for symbols in (2, 256, 4096, 65534):
    jobs = 4 * symbols
    row = json.loads(subprocess.check_output([exe, str(jobs), "1", "0", str(symbols)]))
    assert row["symbols"] == symbols and row["probes"] == jobs
for symbols in ("0", "3", "6", "65536", "4x"):
    result = subprocess.run([exe, "64", "1", "0", symbols], capture_output=True)
    assert result.returncode and not result.stdout and result.stderr
