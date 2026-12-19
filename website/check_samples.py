"""Check the shipped samples and replay them in memory. Run with python3 -B."""

import base64
from collections import defaultdict
import gzip
import json
from pathlib import Path
import subprocess
import sys


REPLAY = Path(__file__).resolve().parents[1] / "build/local-final/release/replay_rows"
START = 34_200_000_000_000


def frames(raw):
    offset = 0
    while offset < len(raw):
        length = int.from_bytes(raw[offset:offset + 2], "big")
        offset += 2
        message = raw[offset:offset + length]
        assert len(message) == length and length >= 11
        timestamp = int.from_bytes(message[5:11], "big")
        assert START <= timestamp < START + 140_000_000_000
        yield (timestamp - START) // 1_000_000_000, message
        offset += length


def check_market(raw):
    # Replay the displayed prices independently of the generator. Native replay
    # checks quantities and order ownership, including every partial execution.
    books = {loc: {} for loc in (1, 2, 3)}
    prints = defaultdict(list)
    messages = list(frames(raw))
    assert len(messages) < 9000
    assert int.from_bytes(messages[0][1][5:11], "big") == START
    for i, (second, msg) in enumerate(messages):
        kind, loc = chr(msg[0]), int.from_bytes(msg[1:3], "big")
        ref = msg[11:19]
        if kind == "R":
            assert msg[11:19].rstrip() == {1: b"AAPL", 2: b"MSFT", 3: b"NVDA"}[loc]
        elif kind in "AF":
            books[loc][ref] = (msg[19:20], int.from_bytes(msg[32:36], "big"))
        elif kind == "U":
            side, _ = books[loc].pop(ref)
            books[loc][msg[19:27]] = (side, int.from_bytes(msg[31:35], "big"))
        elif kind == "D":
            del books[loc][ref]
        elif kind in "ECP":
            if kind == "C":
                assert msg[31:32] == b"Y"
            price = books[loc][ref][1] if kind == "E" else int.from_bytes(msg[32:36], "big")
            pos = 20 if kind == "P" else 19
            qty = int.from_bytes(msg[pos:pos + 4], "big")
            assert price > 0 and price % 100 == 0 and qty > 0
            prints[loc, second].append((price, qty))

        if i + 1 == len(messages) or messages[i + 1][0] != second:
            for locate, book in books.items():
                tape = prints[locate, second]
                assert 4 <= len(tape) <= 8
                close = tape[-1][0]
                for side, sign in ((b"B", -1), (b"S", 1)):
                    prices = {price for direction, price in book.values() if direction == side}
                    assert prices == {close + sign * n * 100 for n in range(1, 9)}
    assert len(prints) == 420
    return len(messages), sum(map(len, prints.values()))


def main():
    sample_js = Path(__file__).with_name("samples.js").read_text(encoding="ascii")
    prefix = "window.TICK_SAMPLES = "
    assert sample_js.startswith(prefix) and sample_js.endswith(";\n")
    samples = json.loads(sample_js[len(prefix):-2])
    assert [s["id"] for s in samples] == ["open", "burst", "calm", "pair_train", "pair_test"]
    binary = sys.argv[1] if len(sys.argv) > 1 else REPLAY
    for sample in samples:
        raw = base64.b64decode(sample["data"], validate=True)
        count, trades = check_market(raw)
        rows = subprocess.check_output([binary, "300", "2"], input=gzip.compress(raw)).decode()
        assert "locked_or_crossed" not in rows
        totals = next(row for row in rows.splitlines() if row.startswith("totals\t"))
        records, symbols, jobs, eligible, missed, censored, intrinsic, recovered = map(
            int, totals.split()[1:])
        assert records == count and symbols == censored == 3
        assert intrinsic > 0 and recovered > 0 and intrinsic + recovered == missed < eligible
        print(f"{sample['id']:5}  {count} records  {trades} prints  {jobs} jobs  "
              f"{eligible} scored  {intrinsic} intrinsic  {recovered} recoverable")


if __name__ == "__main__":
    main()
