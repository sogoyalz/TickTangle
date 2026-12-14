"""Check receipt bytes, digests, and rejection across separate processes."""

import gzip
import hashlib
import struct
import subprocess
import sys
import tempfile
from pathlib import Path


RUNNER = Path(__file__).resolve().parents[2] / "python" / "analysis" / "replay_receipt.py"


def frame(message_type, locate, time_ns, fields):
    header = struct.pack(">cHH", message_type, locate, 0) + time_ns.to_bytes(6, "big")
    return struct.pack(">H", len(header) + len(fields)) + header + fields


def fixture(with_competitor=False, deadline=6):
    stock = b"AAPL    "

    def add(time_ns, order, side, price):
        fields = struct.pack(">QcI8sI", order, side, 10, stock, price)
        return frame(b"A", 1, time_ns, fields)

    competitor = []
    if with_competitor:
        peer = b"MSFT    "
        competitor = [
            frame(b"R", 2, 1, peer + bytes(20)),
            frame(b"A", 2, 2, struct.pack(">QcI8sI", 1, b"B", 10, peer, 200)),
        ]
    return b"".join([
        frame(b"S", 0, 0, b"O"),
        frame(b"R", 1, 0, stock + bytes(20)),
        frame(b"H", 1, 1, stock + b"T     "),
        frame(b"S", 0, 1, b"Q"),
        *competitor,
        add(2, 1, b"B", 100),
        add(2, 2, b"S", 110),
        add(3, 3, b"B", 101),
        add(3, 4, b"B", 90),
        add(deadline, 5, b"B", 102),
        frame(b"S", 0, deadline + 1, b"C"),
    ])


def run(executable, archive, *, cost=1, workers=2, check=True):
    return subprocess.run(
        [sys.executable, "-B", RUNNER, executable, archive, "--cost-ns", str(cost),
         "--workers", str(workers)],
        capture_output=True,
        check=check,
        timeout=20,
    )


def expected_receipt(compressed):
    digest = hashlib.sha256(compressed).hexdigest()
    rows = [
        "ticktangle_replay_receipt\t5",
        f"archive_sha256\t{digest}",
        "config\t1\t2\tlocate_mod_workers\texchange_ns_reject_inversions\tordinal_ties\tfull_session",
        "totals\t10\t1\t5\t1\t1\t1\t1\t0",
        "message\tA\t5",
        "message\tH\t1",
        "message\tR\t1",
        "message\tS\t3",
        "owner\t1\t1\tAAPL    ",
        "exclusion\t1\tmissing_side\t1",
        "exclusion\t1\tsession_end\t1",
        "version\t1\t8\t3\t101\t110\t9\t6\t-",
        "version\t1\t9\t6\t102\t110\t-\t-\tsession_end",
        "job\t5\t1\tA\t1\t2\t2\t3\t2\t3",
        "job\t6\t1\tA\t1\t2\t3\t4\t3\t4",
        "job\t7\t1\tA\t1\t3\t4\t5\t4\t5",
        "job\t8\t1\tA\t1\t3\t5\t6\t5\t6",
        "job\t9\t1\tA\t1\t6\t6\t7\t6\t7",
        "score\t1\t8\t9\t3\t6\t1\t6\t0\tintrinsic",
        "busy\t8\t1\t2\t3\t5\t6\t6",
        "ahead\t8\t5\t1\t2\t3\tcompleted_before_arrival\t0",
        "ahead\t8\t6\t1\t3\t4\tqueued_ahead\t1",
        "ahead\t8\t7\t1\t4\t5\tqueued_ahead\t1",
    ]
    content = ("\n".join(rows) + "\n").encode("ascii")
    return content + f"receipt_sha256\t{hashlib.sha256(content).hexdigest()}\n".encode("ascii")


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def main():
    executable = sys.argv[1]
    with tempfile.TemporaryDirectory() as temporary:
        directory = Path(temporary)
        archive = directory / "session.gz"
        copy = directory / "renamed.gz"
        compressed = gzip.compress(fixture(), mtime=0)
        archive.write_bytes(compressed)
        copy.write_bytes(compressed)

        first = run(executable, archive).stdout
        require(first == run(executable, copy).stdout, "repeat changed canonical bytes")
        require(first == expected_receipt(compressed), f"receipt disagrees with hand ledger\n{first!r}")
        changed_cost = run(executable, archive, cost=2).stdout
        require(first.splitlines()[-1] != changed_cost.splitlines()[-1],
                "service cost did not affect receipt digest")
        changed_owner = run(executable, archive, workers=1).stdout
        require(first.splitlines()[-1] != changed_owner.splitlines()[-1],
                "worker configuration did not affect receipt digest")

        copy.write_bytes(gzip.compress(fixture(), mtime=1))
        require(run(executable, copy).stdout == expected_receipt(copy.read_bytes()),
                "receipt did not hash the exact compressed input")
        require(copy.read_bytes() != compressed, "fixture did not change compressed bytes")

        copy.write_bytes(gzip.compress(fixture(with_competitor=True, deadline=7), mtime=0))
        competed = run(executable, copy, workers=1).stdout
        require(b"job\t7\t1\tA\t0\t2\t3\t4\t2\t3" in competed.splitlines(),
                "receipt mixed up shared and isolated timings")
        require(b"score\t1\t10\t11\t4\t7\t1\t6\t1\tisolation_recoverable" in competed.splitlines(),
                "shared deadline equality should be an isolation-recoverable miss")
        require(b"totals\t12\t2\t6\t1\t1\t1\t0\t1" in competed.splitlines(),
                "recoverable miss did not reconcile with archive totals")
        require(b"busy\t10\t0\t2\t3\t6\t7\t6" in competed.splitlines() and
                b"ahead\t10\t6\t2\t2\t3\tcompleted_before_arrival\t0" in competed.splitlines(),
                "receipt did not trace the earlier rival that contributed inherited delay")
        require(b"remove\t10\t2\t6\t1\t1" in competed.splitlines(),
                "receipt did not report the individual removal and rescue")
        dedicated = run(executable, copy, workers=2).stdout
        require(b"score\t1\t10\t11\t4\t6\t0\t6\t0\ton_time" in dedicated.splitlines(),
                "dedicated workers should recover the quote")
        require(b"totals\t12\t2\t6\t1\t0\t1\t0\t0" in dedicated.splitlines(),
                "dedicated workers should have zero isolation-recoverable misses")

        corrupt = bytearray(compressed)
        corrupt[-8] ^= 1
        for invalid in (bytes(corrupt), compressed[:-1], gzip.compress(fixture()[:-14])):
            copy.write_bytes(invalid)
            result = run(executable, copy, check=False)
            require(result.returncode != 0 and not result.stdout, "invalid archive emitted a receipt")
        for overrides in ({"cost": 0}, {"workers": 0}, {"cost": 2**64}):
            result = run(executable, archive, check=False, **overrides)
            require(result.returncode != 0 and not result.stdout, "invalid settings emitted a receipt")


if __name__ == "__main__":
    main()
