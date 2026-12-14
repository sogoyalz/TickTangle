"""Run a validated archive replay and write its canonical receipt to stdout."""

import argparse
import hashlib
import subprocess
import sys
import tempfile
from pathlib import Path


def write_receipt(executable, archive, cost_ns, workers, destination):
    input_digest = hashlib.sha256()
    with archive.open("rb") as source, tempfile.TemporaryFile() as rows:
        with subprocess.Popen(
            [str(executable.resolve()), str(cost_ns), str(workers)],
            stdin=subprocess.PIPE,
            stdout=rows,
        ) as replay:
            try:
                with replay.stdin as pipe:
                    while block := source.read(1024 * 1024):
                        input_digest.update(block)
                        pipe.write(block)
            except BrokenPipeError:
                # A rejected archive can close stdin before all bytes arrive.
                if replay.wait() == 0:
                    raise
            if replay.wait() != 0:
                raise ValueError("native replay rejected the run")

        receipt_digest = hashlib.sha256()
        header = f"ticktangle_replay_receipt\t3\narchive_sha256\t{input_digest.hexdigest()}\n"
        header = header.encode("ascii")
        receipt_digest.update(header)
        destination.write(header)
        rows.seek(0)
        while block := rows.read(1024 * 1024):
            receipt_digest.update(block)
            destination.write(block)
        destination.write(f"receipt_sha256\t{receipt_digest.hexdigest()}\n".encode("ascii"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--cost-ns", type=int, required=True)
    parser.add_argument("--workers", type=int, required=True)
    args = parser.parse_args()
    try:
        write_receipt(args.executable, args.archive, args.cost_ns, args.workers, sys.stdout.buffer)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
