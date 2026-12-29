"""Check receipt bytes, digests, and rejection across separate processes."""

import gzip
import hashlib
import os
import struct
import subprocess
import sys
import tempfile
from pathlib import Path


RUNNER = Path(__file__).resolve().parents[2] / "python" / "analysis" / "replay_receipt.py"


from replay_fixture import fixture, frame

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
        "totals\t11\t1\t5\t1\t1\t1\t1\t0",
        "message\tA\t5",
        "message\tH\t1",
        "message\tR\t1",
        "message\tS\t4",
        "owner\t1\t1\tAAPL    ",
        "exclusion\t1\tnontrading\t1",
        "exclusion\t1\tmissing_side\t1",
        "exclusion\t1\tsession_end\t1",
        "version\t1\t8\t3\t101\t110\t9\t6\t-",
        "version\t1\t9\t6\t102\t110\t-\t-\tnontrading",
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


def spilled_history_fixture():
    """Interleave quote streams and keep the first misses behind a long busy prefix."""
    stocks = {3: b"NVDA    ", 1: b"AAPL    ", 2: b"MSFT    "}

    def event(time, code):
        return frame(b"S", 0, time, code)

    def add(locate, time, order, side, price):
        fields = struct.pack(">QcI8sI", order, side, 10, stocks[locate], price)
        return frame(b"A", locate, time, fields)

    def delete(locate, time, order):
        return frame(b"D", locate, time, struct.pack(">Q", order))

    wire = bytearray(event(0, b"O"))
    for locate, stock in stocks.items():
        wire += frame(b"R", locate, 0, stock + bytes(20))
        wire += frame(b"H", locate, 0, stock + b"T     ")
    wire += event(1, b"Q")
    for locate in stocks:
        wire += add(locate, 2, 1, b"B", 100)
        wire += add(locate, 2, 2, b"S", 140)
    for index in range(555):
        locate = index % 3 + 1
        wire += add(locate, 2, 3, b"B", 90)
        wire += delete(locate, 2, 3)
    for index in range(145):
        for locate in stocks:
            time = 3 + 2 * index
            order = 4 + index // 2
            wire += delete(locate, time, order) if index % 2 else add(locate, time, order, b"B", 110)
    wire += event(300, b"M") + event(301, b"C")
    return wire


def check_spilled_history(executable, archive):
    compressed = gzip.compress(spilled_history_fixture(), mtime=0)
    archive.write_bytes(compressed)
    lines = run(executable, archive, cost=4).stdout.splitlines(keepends=True)
    native = b"".join(lines[2:-1])
    # Canonical native rows captured from the in-memory replay before disk spooling.
    require(hashlib.sha256(native).hexdigest() == "c6f7d99aadb44a226e6abc1399e4c477617d13c01a8ef4dbf1cf6abc55ad1ae8",
            "spilled jobs, quote rows, or busy-period output changed")

    scratch = archive.parent / "scratch"
    scratch.mkdir()
    command = [executable, "4", "2"]
    direct = subprocess.run(command, input=compressed, capture_output=True, check=True, timeout=20,
                            env={**os.environ, "TMPDIR": str(scratch)})
    require(direct.stdout == native and not list(scratch.iterdir()),
            "private scratch changed output or left named files")
    unavailable = subprocess.run(command, input=compressed, capture_output=True, timeout=20,
                                 env={**os.environ, "TMPDIR": str(scratch / "missing")})
    require(unavailable.returncode != 0 and not unavailable.stdout, "replay emitted rows without usable scratch")

    corrupt = bytearray(compressed)
    corrupt[-8] ^= 1
    archive.write_bytes(corrupt)
    rejected = run(executable, archive, cost=4, check=False)
    require(rejected.returncode != 0 and not rejected.stdout, "corrupt trailer published spilled history")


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
        require(b"totals\t13\t2\t6\t1\t1\t1\t0\t1" in competed.splitlines(),
                "recoverable miss did not reconcile with archive totals")
        require(b"busy\t10\t0\t2\t3\t6\t7\t6" in competed.splitlines() and
                b"ahead\t10\t6\t2\t2\t3\tcompleted_before_arrival\t0" in competed.splitlines(),
                "receipt did not trace the earlier rival that contributed inherited delay")
        require(b"remove\t10\t2\t6\t1\t1" in competed.splitlines(),
                "receipt did not report the individual removal and rescue")
        dedicated = run(executable, copy, workers=2).stdout
        require(b"score\t1\t10\t11\t4\t6\t0\t6\t0\ton_time" in dedicated.splitlines(),
                "dedicated workers should recover the quote")
        require(b"totals\t13\t2\t6\t1\t0\t1\t0\t0" in dedicated.splitlines(),
                "dedicated workers should have zero isolation-recoverable misses")
        # Without the rival the target finishes exactly at its deadline, which is still late.
        copy.write_bytes(gzip.compress(fixture(with_competitor=True, deadline=6), mtime=0))
        tied = run(executable, copy, workers=1).stdout.splitlines()
        require(b"remove\t10\t2\t6\t1\t0" in tied, "finishing at the deadline is not a rescue")
        # A rival that completes at the next arrival belongs to an earlier busy period.
        rival = struct.pack(">QcI8sI", 1, b"B", 10, b"MSFT    ", 200)
        early = fixture(with_competitor=True, deadline=6).replace(
            frame(b"A", 2, 2, rival), frame(b"A", 2, 1, rival))
        copy.write_bytes(gzip.compress(early, mtime=0))
        drained = run(executable, copy, workers=1).stdout.splitlines()
        require(b"job\t6\t2\tA\t0\t1\t1\t2\t1\t2" in drained and
                b"busy\t10\t0\t2\t3\t5\t6\t6" in drained and
                not any(row.startswith((b"ahead\t10\t6\t", b"remove\t")) for row in drained),
                "a drained worker carried an earlier rival into the busy period")
        check_spilled_history(executable, copy)

        wire = fixture()
        for event, timestamp, label in ((b"Q", 1, b"Start"), (b"M", 7, b"End")):
            boundary = frame(b"S", 0, timestamp, event)
            assert wire.count(boundary) == 1
            copy.write_bytes(gzip.compress(wire.replace(boundary, b""), mtime=0))
            result = run(executable, copy, check=False)
            require(result.returncode != 0 and not result.stdout and
                    b"ITCH record 10 at uncompressed byte offset " in result.stderr and
                    b"(type S): incomplete scoring session: missing " + label in result.stderr,
                    "missing market-hours boundary did not reject with context")

        first_order = frame(b"A", 1, 2, bytes.fromhex("0000000000000001") + b"B" +
                            bytes.fromhex("0000000a") + b"AAPL    " + bytes.fromhex("00000064"))
        duplicate_offset = wire.index(first_order) + len(first_order)
        copy.write_bytes(gzip.compress(wire.replace(first_order, first_order * 2), mtime=0))
        result = run(executable, copy, check=False)
        require(result.returncode != 0 and not result.stdout and
                f"ITCH record 6 at uncompressed byte offset {duplicate_offset} (type A): duplicate live order"
                .encode("ascii") in result.stderr, "book failure lacked record context")

        last_frame = frame(b"A", 1, 6, bytes(25))
        last_update = wire.index(last_frame[:13])
        no_eligible = wire[:last_update] + wire[last_update + len(last_frame):]
        copy.write_bytes(gzip.compress(no_eligible, mtime=0))
        require(b"totals\t10\t1\t4\t0\t0\t1\t0\t0" in run(executable, copy).stdout.splitlines(),
                "complete session with zero eligible quotes should still produce a receipt")

        corrupt = bytearray(compressed)
        corrupt[-8] ^= 1
        copy.write_bytes(corrupt)
        result = run(executable, copy, check=False)
        require(result.returncode != 0 and not result.stdout and
                b"gzip archive at compressed byte position " in result.stderr,
                "bad gzip trailer lacked compressed stream context")
        for invalid in (compressed[:-1], gzip.compress(fixture()[:-14])):
            copy.write_bytes(invalid)
            result = run(executable, copy, check=False)
            require(result.returncode != 0 and not result.stdout, "invalid archive emitted a receipt")
        for overrides in ({"cost": 0}, {"workers": 0}, {"cost": 2**64}):
            result = run(executable, archive, check=False, **overrides)
            require(result.returncode != 0 and not result.stdout, "invalid settings emitted a receipt")


if __name__ == "__main__":
    main()
