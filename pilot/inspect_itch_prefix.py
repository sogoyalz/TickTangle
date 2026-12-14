import argparse
import hashlib
import json
import zlib
from collections import Counter
from pathlib import Path


MAX_COMPRESSED = 256 * 1024
MAX_INFLATED = 4 * 1024 * 1024
BODY_LENGTHS = {
    "S": 12, "R": 39, "H": 25,
    "A": 36, "F": 40, "E": 31, "C": 36, "X": 23, "D": 19, "U": 35,
    "P": 44, "Q": 40, "B": 19,
}
DISPLAYED_DELTAS = frozenset("AFECXDU")


def count_frames(raw, gzip_eof):
    offset = 0
    counts = Counter()
    events = Counter()
    first_ns = last_ns = None
    inversions = 0
    while len(raw) - offset >= 2:
        length = int.from_bytes(raw[offset:offset + 2], "big")
        if not 11 <= length <= 255:
            raise ValueError(f"invalid body length at byte {offset}")
        end = offset + 2 + length
        if end > len(raw):
            break
        body = raw[offset + 2:end]
        message_type = chr(body[0])
        if message_type not in BODY_LENGTHS:
            raise ValueError(f"unsupported message type 0x{body[0]:02x} at byte {offset}")
        if length != BODY_LENGTHS[message_type]:
            raise ValueError(f"unexpected length for {message_type} at byte {offset}")
        timestamp_ns = int.from_bytes(body[5:11], "big")
        if timestamp_ns >= 86_400_000_000_000:
            raise ValueError(f"timestamp outside session date at byte {offset}")
        if first_ns is None:
            if message_type != "S" or body[11] != ord("O"):
                raise ValueError("archive prefix must start with an S/O record")
            first_ns = timestamp_ns
        if last_ns is not None and timestamp_ns < last_ns:
            inversions += 1
        last_ns = timestamp_ns
        if message_type == "S":
            events[f"0x{body[11]:02x}"] += 1
        counts[message_type] += 1
        offset = end
    remainder = len(raw) - offset
    if gzip_eof and remainder:
        raise ValueError("gzip member ended inside a frame")
    if not counts:
        raise ValueError("no complete supported frames in prefix")
    return {
        "complete_frames": sum(counts.values()),
        "frame_counts": dict(counts),
        "system_event_bytes": dict(events),
        "displayed_delta_frames": sum(counts[kind] for kind in DISPLAYED_DELTAS),
        "trailing_unparsed_bytes": remainder,
        "first_timestamp_ns": first_ns,
        "last_timestamp_ns": last_ns,
        "timestamp_inversions": inversions,
    }


def inspect_prefix(compressed):
    if not 0 < len(compressed) <= MAX_COMPRESSED:
        raise ValueError(f"compressed prefix must contain 1–{MAX_COMPRESSED} bytes")
    inflater = zlib.decompressobj(16 + zlib.MAX_WBITS)
    raw = inflater.decompress(compressed, MAX_INFLATED + 1)
    if len(raw) > MAX_INFLATED or inflater.unconsumed_tail:
        raise ValueError("inflated prefix exceeds byte cap")
    if inflater.unused_data:
        raise ValueError("unexpected bytes after first gzip member")
    receipt = count_frames(raw, inflater.eof)
    receipt.update(
        compressed_bytes=len(compressed),
        compressed_sha256=hashlib.sha256(compressed).hexdigest(),
        inflated_bytes=len(raw),
        gzip_member_eof=inflater.eof,
    )
    return receipt


def main():
    parser = argparse.ArgumentParser(description="Inspect framing in a bounded local ITCH gzip prefix.")
    parser.add_argument("prefix", type=Path)
    args = parser.parse_args()
    try:
        with args.prefix.open("rb") as source:
            compressed = source.read(MAX_COMPRESSED + 1)
        receipt = inspect_prefix(compressed)
    except (OSError, ValueError, zlib.error) as error:
        parser.exit(1, f"prefix inspection failed: {error}\n")
    print(json.dumps(receipt, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
