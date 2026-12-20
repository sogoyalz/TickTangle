"""Self-contained native replay checks with one raw Zstandard block."""
import hashlib
from pathlib import Path
import struct
import subprocess
import sys
import tempfile


def check(exe, root):
    path = root/'blocks.bin'
    payload = struct.pack('>QcI8sI', 7, b'B', 11, b'TEST    ', 12345)
    record = bytes([1,10,36,65,0,0]) + payload
    # Single segment, one-byte content size, final raw block.
    packed = bytes.fromhex('28b52ffd20') + bytes([len(record)]) + (
        1 + (len(record) << 3)).to_bytes(3, 'little') + record
    path.write_bytes(packed)
    pin = hashlib.sha256(packed).hexdigest()
    request = f'1\n1 TEST 1\n0 {len(packed)} {len(record)} 10 10 {pin}\n'.encode()

    def run(data, after=0):
        return subprocess.run([exe,path,'1','20',str(after)],input=data,
                              capture_output=True,timeout=5)

    frame = struct.pack('>HcHH',36,b'A',1,0) + (10).to_bytes(6,'big') + payload
    expected = b'1 TEST H T 0\n1 TEST H T 1\n7 B 11 12345\n1\n1\n'+frame
    result = run(request)
    if result.returncode or result.stdout != expected:
        raise ValueError('Unexpected initial, terminal or binary replay result')
    if run(request, 2).returncode != 1:
        raise ValueError('Missing cursor accepted')
    for index in range(3):
        for invalid in ('', '-1', '+1', ' 1', '1junk', '18446744073709551616'):
            args = ['1','20','0']
            args[index] = invalid
            bad = subprocess.run([exe,path,*args],input=request,capture_output=True,timeout=5)
            if bad.returncode != 1 or bad.stdout:
                raise ValueError(f'Malformed argument accepted at {index}: {invalid!r}')
    path.write_bytes(packed[:-1])
    result = run(request)
    if result.returncode != 1 or result.stdout:
        raise ValueError('Truncated block accepted')
    path.write_bytes(packed[:-1]+b'!')
    result = run(request)
    if result.returncode != 1 or result.stdout:
        raise ValueError('Changed block accepted')


if __name__=='__main__':
    with tempfile.TemporaryDirectory() as directory:
        check(sys.argv[1],Path(directory))
