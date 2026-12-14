"""Write small synthetic wire and gzip inputs for the decoder fuzz smoke test."""

import gzip
import sys
from pathlib import Path


def frame(message_type, payload, locate=0):
    body = message_type + locate.to_bytes(2, "big") + bytes(8) + payload
    return len(body).to_bytes(2, "big") + body


def main():
    output = Path(sys.argv[1])
    output.mkdir(parents=True, exist_ok=True)
    stock = b"AAPL    "
    directory = frame(b"R", stock + bytes(20), 1)
    add = frame(b"A", bytes.fromhex("0123456789abcdef") + b"B" + bytes.fromhex("00000064")
                + stock + bytes.fromhex("00123456"), 1)
    session = frame(b"S", b"O") + directory + add + frame(b"S", b"C")
    compressed = gzip.compress(session, mtime=0)
    (output / "session.itch").write_bytes(session)
    (output / "session.gz").write_bytes(compressed)
    (output / "truncated.gz").write_bytes(compressed[:-1])


if __name__ == "__main__":
    main()
