import argparse
import hashlib
import json
import re
from datetime import date
import zlib
from collections import Counter
from pathlib import Path
from time import perf_counter_ns


MAX_COMPRESSED = 256 * 1024
MAX_INFLATED = 4 * 1024 * 1024
BODY_LENGTHS = {
    "S": 12, "R": 39, "H": 25,
    "A": 36, "F": 40, "E": 31, "C": 36, "X": 23, "D": 19, "U": 35,
    "Y": 20, "L": 26, "V": 35, "W": 12, "K": 28, "J": 35, "h": 21, "N": 20, "O": 48,
    "P": 44, "Q": 40, "B": 19, "I": 50,
}
DISPLAYED_DELTAS = frozenset("AFECXDU")


def diagnostic_tick(previous_max, raw):
    """Return the prefix maximum and whether this diagnostic tick ties its predecessor."""
    current = raw if previous_max is None else max(previous_max, raw)
    return current, current == previous_max


def count_frames(raw, gzip_eof):
    offset = 0
    counts = Counter()
    events = Counter()
    first_ns = last_ns = None
    inversions = raw_ties = prefix_ties = adjusted = max_shift = 0
    high = None
    while len(raw) - offset >= 2:
        length = int.from_bytes(raw[offset:offset + 2], "big")
        if not 11<=length<=50:
            raise ValueError(f"invalid body length at byte {offset}")
        end = offset + 2 + length
        body = raw[offset + 2:end]
        if not body:
            if length not in BODY_LENGTHS.values():
                raise ValueError(f'invalid body length at byte {offset}')
            break
        message_type = chr(body[0])
        if message_type not in BODY_LENGTHS:
            raise ValueError(f"unsupported message type 0x{body[0]:02x} at byte {offset}")
        if length != BODY_LENGTHS[message_type]:
            raise ValueError(f"unexpected length for {message_type} at byte {offset}")
        if len(body)<11:
            break
        timestamp_ns = int.from_bytes(body[5:11], "big")
        if timestamp_ns >= 86_400_000_000_000:
            raise ValueError(f"timestamp outside session date at byte {offset}")
        if end > len(raw):
            break
        if first_ns is None:
            if message_type != "S" or body[11] != ord("O"):
                raise ValueError("archive prefix must start with an S/O record")
            first_ns = timestamp_ns
        if last_ns is not None and timestamp_ns < last_ns:
            inversions += 1
        raw_ties += timestamp_ns == last_ns
        high, tied = diagnostic_tick(high, timestamp_ns)
        prefix_ties += tied
        adjusted += high != timestamp_ns
        max_shift = max(max_shift, high - timestamp_ns)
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
        "complete_frame_bytes": offset,
        "complete_frames_sha256": hashlib.sha256(memoryview(raw)[:offset]).hexdigest(),
        "frame_counts": dict(counts),
        "system_event_bytes": dict(events),
        "displayed_delta_frames": sum(counts[kind] for kind in DISPLAYED_DELTAS),
        "trailing_unparsed_bytes": remainder,
        "first_timestamp_ns": first_ns,
        "last_timestamp_ns": last_ns,
        "timestamp_inversions": inversions,
        "raw_timestamp_ties": raw_ties,
        "diagnostic_prefix_max": dict(last_ns=high, ties=prefix_ties, adjusted=adjusted,
                                      max_shift_ns=max_shift),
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
        inflated_prefix_sha256=hashlib.sha256(raw).hexdigest(),
        gzip_member_eof=inflater.eof,
    )
    return receipt


FIRST_REQUEST = 4096
PILOT_DAYS = ("2025-12-08","2025-12-09")


def read_bounded(path, limit):
    if path.is_symlink() or not path.is_file():
        raise ValueError("expected a direct local file")
    with path.open("rb") as source:
        data = source.read(limit+1)
    if len(data)>limit:
        raise ValueError("file exceeds byte cap")
    return data


def unique(pairs):
    if len(dict(pairs))!=len(pairs):
        raise ValueError("duplicate range field")
    return dict(pairs)


def inspect_range(prefix, record, pin, day, size=FIRST_REQUEST, first_sha256=None):
    """Check a saved response against independently retained metadata. No network access."""
    if day not in PILOT_DAYS or type(size) is not int or not FIRST_REQUEST<=size<=MAX_COMPRESSED:
        raise ValueError("expected a pilot date and bounded byte count")
    raw = read_bounded(record,16384)
    if hashlib.sha256(raw).hexdigest()!=pin:
        raise ValueError("wrong range record pin")
    fields = json.loads(raw,object_pairs_hook=unique)
    required = {"schema","day","file","scope","provider","source_id","authorization",
                "status","content_range","content_length","sha256"}
    if (not isinstance(fields,dict) or set(fields)!=required or type(fields["schema"]) is not int or
            fields["schema"]!=1 or fields["scope"] not in ("synthetic","nasdaq_v1") or
            fields["day"]!=day or fields["file"]!=date.fromisoformat(day).strftime("S%m%d%y-v50.txt.gz") or
            not all(isinstance(fields[k],str) and fields[k].strip() for k in
                    ("provider","source_id","authorization","content_range","sha256"))):
        raise ValueError("invalid range provenance")
    if fields["scope"]!="synthetic" and not (Path(__file__).resolve().parents[1]/".git").exists():
        raise ValueError("standalone copies support synthetic input only")
    match = re.fullmatch(r"bytes 0-([1-9][0-9]{0,5})/([1-9][0-9]{0,19})", fields["content_range"])
    if (type(fields["status"]) is not int or fields["status"]!=206 or not match or
            int(match[1])+1!=size or int(match[2])<=size or
            type(fields["content_length"]) is not int or fields["content_length"]!=size):
        raise ValueError("expected the requested partial response from byte zero")
    start = perf_counter_ns()
    data = read_bounded(prefix,size)
    read_ns = perf_counter_ns()-start
    if len(data)!=size or hashlib.sha256(data).hexdigest()!=fields["sha256"]:
        raise ValueError("range body differs from the record")
    first = hashlib.sha256(data[:FIRST_REQUEST]).hexdigest()
    if (size>FIRST_REQUEST or first_sha256 is not None) and first!=first_sha256:
        raise ValueError("expected original 4096-byte prefix pin")
    start = perf_counter_ns()
    result = inspect_prefix(data)
    inspect_ns = perf_counter_ns()-start
    if result["gzip_member_eof"]:
        raise ValueError("member ended before declared archive size")
    result.update(scope=fields["scope"],day=day,range_record_sha256=pin,first_sha256=first,
                  declared_archive_bytes=int(match[2]),full_archive_verified=False,
                  elapsed_ns=dict(local_read=read_ns,inspect=inspect_ns))
    return result


def main():
    parser = argparse.ArgumentParser(description="Inspect framing in a bounded local ITCH gzip prefix.")
    parser.add_argument("prefix", type=Path)
    parser.add_argument("--range-record",type=Path)
    parser.add_argument("--record-pin")
    parser.add_argument("--day",choices=PILOT_DAYS)
    parser.add_argument("--requested-bytes",type=int)
    parser.add_argument("--first-sha256")
    args = parser.parse_args()
    try:
        if any(x is not None for x in (args.range_record,args.record_pin,args.day,
                                        args.requested_bytes,args.first_sha256)):
            if not (args.range_record and args.record_pin and args.day):
                parser.error("range verification requires --range-record, --record-pin and --day")
            size = FIRST_REQUEST if args.requested_bytes is None else args.requested_bytes
            receipt = inspect_range(args.prefix,args.range_record,args.record_pin,args.day,size,args.first_sha256)
        else:
            receipt = inspect_prefix(read_bounded(args.prefix,MAX_COMPRESSED))
    except (OSError, ValueError, zlib.error) as error:
        parser.exit(1, f"prefix inspection failed: {error}\n")
    print(json.dumps(receipt, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
