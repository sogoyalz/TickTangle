"""Generate the self-contained gzip archive used in the profiler smoke demo."""

import argparse
import gzip
import io
import struct
from pathlib import Path


def synthetic_gzip(wire):
    """Use the same timestamp, empty filename and OS-neutral header on all hosts."""
    buffer = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buffer, compresslevel=9, mtime=0) as archive:
        archive.write(wire)
    return buffer.getvalue()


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
        frame(b"S", 0, deadline + 1, b"M"),
        frame(b"S", 0, deadline + 2, b"C"),
    ])



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--case", choices=("intrinsic", "rival"), default="rival")
    args = parser.parse_args()
    rival = args.case == "rival"
    with args.archive.open("xb") as output:
        with gzip.GzipFile(fileobj=output, filename="", mode="wb", mtime=0) as compressed:
            compressed.write(fixture(with_competitor=rival, deadline=7 if rival else 6))


if __name__ == "__main__":
    main()
