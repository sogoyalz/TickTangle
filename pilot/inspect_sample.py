import argparse
import csv
import hashlib
import json
import re
from collections import Counter
from itertools import zip_longest
from pathlib import Path
from typing import NamedTuple


NANOSECONDS = 1_000_000_000
OPEN_NS = (9 * 3600 + 30 * 60) * NANOSECONDS
CLOSE_NS = 16 * 3600 * NANOSECONDS
MISSING_PRICE = 9_999_999_999
TIMESTAMP = re.compile(r"([0-9]{1,5})(?:\.([0-9]{1,12}))?")


def timestamp_ticks(value, fractional_digits):
    match = TIMESTAMP.fullmatch(value)
    if match is None or len(match[2] or "") > fractional_digits:
        raise ValueError(f"expected decimal seconds with at most {fractional_digits} fractional digits")
    seconds = int(match[1])
    if seconds >= 86400:
        raise ValueError("timestamp is outside its session date")
    return seconds * 10**fractional_digits + int((match[2] or "").ljust(fractional_digits, "0"))


class Snapshot(NamedTuple):
    source_row: int
    time_ticks: int
    event: int
    mask: str
    bid: int
    ask: int


def paired_snapshots(message_rows, book_rows, depth, *, picosecond_literals=False):
    fractional_digits = 12 if picosecond_literals else 9
    session_scale = 1000 if picosecond_literals else 1
    open_ticks, close_ticks = OPEN_NS * session_scale, CLOSE_NS * session_scale
    previous_ticks = None
    halted = False
    for row_number, (message, book) in enumerate(zip_longest(message_rows, book_rows), 1):
        try:
            if message is None or book is None:
                raise ValueError("message and book row counts differ")
            if len(message) != 6 or len(book) != 4 * depth:
                raise ValueError("unexpected column count")
            current_ticks = timestamp_ticks(message[0], fractional_digits)
            if previous_ticks is not None and current_ticks < previous_ticks:
                raise ValueError("timestamp inversion")
            event = int(message[1])
            if event not in range(1, 8):
                raise ValueError("unsupported event type")
            ask, ask_size, bid, bid_size = map(int, book[:4])
            if ask_size < 0 or bid_size < 0:
                raise ValueError("negative displayed size")
            if event == 7:
                action = int(message[4])
                if action not in (-1, 0, 1):
                    raise ValueError("unsupported trading state")
                halted = action != 1
        except ValueError as error:
            raise ValueError(f"row {row_number}: {error}") from None

        previous_ticks = current_ticks
        if event == 7:
            mask = "trading_state_message"
        elif not open_ticks <= current_ticks < close_ticks:
            mask = "outside_regular_hours"
        elif halted:
            mask = "halted_or_quoting_only"
        elif event == 6:
            mask = "cross_trade_message"
        elif min(ask, bid, ask_size, bid_size) <= 0 or ask == MISSING_PRICE:
            mask = "missing_side"
        elif bid >= ask:
            mask = "locked_or_crossed"
        else:
            mask = "valid_snapshot"
        yield Snapshot(row_number, current_ticks, event, mask, bid, ask)

    if previous_ticks is None:
        raise ValueError("empty CSV pair")


def inspect_rows(message_rows, book_rows, depth):
    events = Counter()
    masks = Counter()
    previous_ns = None
    first_ns = None
    ties = 0
    for snapshot in paired_snapshots(message_rows, book_rows, depth):
        if first_ns is None:
            first_ns = snapshot.time_ticks
        ties += snapshot.time_ticks == previous_ns
        previous_ns = snapshot.time_ticks
        events[snapshot.event] += 1
        masks[snapshot.mask] += 1
    return {
        "rows": sum(events.values()),
        "first_timestamp_ns": first_ns,
        "last_timestamp_ns": previous_ns,
        "adjacent_timestamp_ties": ties,
        "event_counts": dict(events),
        "snapshot_masks": dict(masks),
    }


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def checked_rows(stream, digest):
    """Hash the exact ASCII lines read by the parser, including original CR/LF."""
    def lines():
        for line in stream:
            digest.update(line.encode("ascii"))
            yield line
    return csv.reader(lines(), strict=True)


def verify_sources(paths, digests):
    pins = {key:value.hexdigest() for key,value in digests.items()}
    if not paths or paths.keys()!=pins.keys() or any(sha256(p)!=pins[k] for k,p in paths.items()):
        raise ValueError("CSV input changed during inspection")
    return pins


def main():
    parser = argparse.ArgumentParser(description="Inspect one ordered pair of local sample CSVs.")
    parser.add_argument("message", type=Path)
    parser.add_argument("book", type=Path)
    parser.add_argument("--depth", type=int, default=10)
    args = parser.parse_args()
    if args.depth < 1:
        parser.error("--depth must be positive")

    paths = {"message":args.message, "book":args.book}
    digests = {key:hashlib.sha256() for key in paths}
    try:
        with (
            args.message.open(encoding="ascii", newline="") as message,
            args.book.open(encoding="ascii", newline="") as book,
        ):
            receipt = inspect_rows(checked_rows(message, digests["message"]),
                                   checked_rows(book, digests["book"]), args.depth)
        receipt["depth"] = args.depth
        receipt["sha256"] = verify_sources(paths, digests)
    except (OSError, ValueError, csv.Error) as error:
        parser.exit(1, f"sample inspection failed: {error}\n")
    print(json.dumps(receipt, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
