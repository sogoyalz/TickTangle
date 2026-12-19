"""Compare initialized, bounded development prefixes, without scoring or fitting."""
import argparse
import gzip
import hashlib
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zlib
from collections import Counter

import inspect_itch_prefix as framing

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/"python/oracle"), str(ROOT/"python/analysis")]
import order_book
import study
from receipt import require
from lock_maps import write_lock

MAX_FRAMES = 300_000
MAX_ENTRIES = 1_000_000


def number(data):
    return int.from_bytes(data, "big")


def read_frames(stream, count):
    require(type(count) is int and 0 < count <= MAX_FRAMES, "invalid requested frame count")
    wire = bytearray()
    for ordinal in range(1, count+1):
        header = stream.read(2)
        size = number(header)
        require(len(header) == 2 and 11 <= size <= 50, f"missing or invalid frame {ordinal}")
        body = stream.read(size)
        require(len(body) == size and framing.BODY_LENGTHS.get(chr(body[0])) == size,
                f"short or unsupported frame {ordinal}")
        wire.extend(header)
        wire.extend(body)
    return bytes(wire)


def sample(args):
    require(args.day in study.DEV, "development dates only")
    require(type(args.frames) is int and 0 < args.frames <= MAX_FRAMES, "invalid requested frame count")
    if args.range_record:
        receipt = framing.inspect_range(args.source, args.range_record, args.pin, args.day,
                                        args.requested_bytes, args.first_sha256)
        del receipt["elapsed_ns"]
        data = framing.read_bounded(args.source, args.requested_bytes)
        require(hashlib.sha256(data).hexdigest() == receipt["compressed_sha256"], "range changed")
        raw = zlib.decompressobj(16+zlib.MAX_WBITS).decompress(data, framing.MAX_INFLATED+1)
        require(args.frames <= receipt["complete_frames"], "insufficient complete range frames")
        return read_frames(io.BytesIO(raw), args.frames), receipt

    require(args.requested_bytes is None and args.first_sha256 is None, "range flags with inventory")
    require(args.inventory.is_file() and not args.inventory.is_symlink(), "expected direct inventory")
    inv = study.load(args.inventory, args.pin)
    days = list(inv["sessions"]) if isinstance(inv, dict) and isinstance(inv.get("sessions"), dict) else []
    study.check_inventory(inv, [args.day] if len(days) == 1 else study.DEV+study.TEST)
    entry = inv["sessions"][args.day]
    require(args.source.name == entry["file"] and args.source.is_file() and not args.source.is_symlink(),
            "wrong or indirect session file")
    require(inv["scope"] == "synthetic" or (ROOT/".git").exists(), "standalone synthetic only")
    # Hash the opened descriptor, then rewind that same file for bounded decompression.
    with args.source.open("rb") as source:
        h = hashlib.sha256()
        for chunk in iter(lambda: source.read(1 << 20), b""):
            h.update(chunk)
        require(h.hexdigest() == entry["sha256"], "compressed source mismatch")
        source.seek(0)
        with gzip.GzipFile(fileobj=source, mode="rb") as stream:
            wire = read_frames(stream, args.frames)
    return wire, dict(scope=inv["scope"], day=args.day, inventory_sha256=args.pin,
                      compressed_sha256=entry["sha256"], full_archive_verified=False)


class Reference:
    def __init__(self):
        self.phase = -1
        self.previous = 0
        self.names = {}
        self.symbols = set()
        self.books = {}
        self.counts = Counter()
        self.transitions = {}
        self.updates = Counter()
        self.entries = self.peak = 0

    def apply(self, ordinal, body):
        kind, loc, tick = chr(body[0]), number(body[1:3]), number(body[5:11])
        require(self.previous <= tick < 86_400_000_000_000, "invalid timestamp")
        self.previous = tick
        self.counts[kind] += 1
        require(self.phase < 5, "frame after close")
        if kind == "S":
            phase = b"OSQMEC".find(body[11:12])
            require(not loc and phase > self.phase and (self.phase >= 0 or phase == 0),
                    "invalid phase transition")
            self.phase = phase
            return
        require(self.phase >= 0, "missing S/O")
        if kind == "R":
            name = body[11:19]
            require(loc and loc not in self.names and name not in self.symbols and
                    name.strip() and all(32 <= b <= 126 for b in name), "invalid directory")
            self.names[loc] = name
            self.symbols.add(name)
        if kind in "HhQAF":
            offset = 24 if kind in "AF" else 19 if kind == "Q" else 11
            require(self.names.get(loc) == body[offset:offset+8], "stock or locate mismatch")
        if kind == "H":
            require(body[19] in b"HPQT", "invalid trading state")
        if kind == "h":
            require(body[19] in b"QBX" and body[20] in b"HT", "invalid operational halt")
        if kind not in framing.DISPLAYED_DELTAS:
            return
        require(loc in self.names, "unregistered order")
        if loc not in self.books:
            self.books[loc] = order_book.ScanBook()
        book = self.books[loc]
        key = number(body[11:19])
        if kind in "AF":
            book.add(order_book.Order(key, chr(body[19]), number(body[32:36]), number(body[20:24])))
        elif kind == "U":
            book.replace(key, number(body[19:27]), number(body[31:35]), number(body[27:31]))
        elif kind == "D":
            book.delete(key)
        elif kind == "X":
            book.cancel(key, number(body[19:23]))
        else:
            require(kind != "C" or body[31] in b"YN", "invalid printability")
            book.execute(key, number(body[19:23]))
        orders, bids, asks = book.snapshot()
        self.entries += len(orders)+len(bids)+len(asks)
        require(self.entries <= MAX_ENTRIES, "snapshot budget exceeded")
        self.peak = max(self.peak, len(orders))
        symbol = self.names[loc].decode("ascii")
        row = f"{ordinal} {loc} {kind} {tick} {symbol} ok"
        row += "".join(f" {o.order_id}:{o.side}:{o.price_ticks}:{o.shares_qty}" for o in orders)
        for side in (bids, asks):
            row += " |" + "".join(f" {price}:{qty}" for price, qty in side)
        expected = (row+"\n").encode("ascii")
        if loc not in self.transitions:
            self.transitions[loc] = hashlib.sha256()
        self.transitions[loc].update(expected)
        self.updates[loc] += 1
        return expected


def compare(wire, count, trace):
    reference = Reference()
    digest = hashlib.sha256()
    offset = mutations = 0
    for ordinal in range(1, count+1):
        size = number(wire[offset:offset+2])
        body = wire[offset+2:offset+2+size]
        offset += size+2
        try:
            expected = reference.apply(ordinal, body)
        except ValueError as exc:
            raise ValueError(f"reference rejected frame {ordinal}: {exc}") from exc
        if expected:
            require(trace.readline(len(expected)+1) == expected, f"trace mismatch at frame {ordinal}")
            digest.update(expected)
            mutations += 1
    require(offset == len(wire) and mutations, "incomplete or empty comparison")
    end = f"end {count} {mutations} {len(reference.books)}\n".encode("ascii")
    require(trace.read(len(end)+1) == end, "wrong or missing final trace counts")
    digest.update(end)
    transitions = {str(loc): dict(updates=reference.updates[loc], sha256=h.hexdigest())
                   for loc, h in reference.transitions.items()}
    return dict(transitions=transitions, external_validation=False, mutations=mutations, instruments=len(reference.books), registered=len(reference.names),
                counts=dict(reference.counts), snapshot_entries=reference.entries,
                peak_orders_per_instrument=reference.peak, trace_sha256=digest.hexdigest())


def run(args):
    wire, source = sample(args)
    base, protocol = study.source_revision(ROOT, source["scope"])
    require(study.sha(ROOT/protocol) == study.PROTOCOL_SHA256, "protocol changed")
    require(not args.trace.is_symlink() and args.trace.is_file(), "expected direct trace executable")
    exe = args.trace.resolve()
    binary = study.sha(exe)
    modules = [Path(__file__), Path(framing.__file__), Path(study.__file__), Path(order_book.__file__),
               ROOT/"tests/integration/order_book_trace.cpp"]
    code = {str(p.resolve().relative_to(ROOT)):study.sha(p) for p in modules}
    with tempfile.TemporaryFile() as trace:
        result = subprocess.run([exe, "--prefix"], input=wire, stdout=trace, stderr=subprocess.DEVNULL,
                                timeout=120)
        if result.returncode not in (0, 1):
            raise RuntimeError(f"trace process exit {result.returncode}")
        trace.seek(0)
        summary = compare(wire, args.frames, trace)
        require(result.returncode == 0, "native trace rejected prefix")
    require(binary == study.sha(exe) and (wire, source) == sample(args), "comparison input changed")
    return dict(schema=1, status="matched", purpose="development_prefix_only", source=source,
                authorized_to_evaluate=False, frames=args.frames, prefix_sha256=hashlib.sha256(wire).hexdigest(),
                base_commit=base, code=code, executable_sha256=binary, **summary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--day", required=True)
    parser.add_argument("--frames", type=int, required=True)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--inventory", type=Path)
    group.add_argument("--range-record", type=Path)
    parser.add_argument("--requested-bytes", type=int)
    parser.add_argument("--first-sha256")
    parser.add_argument("--pin", required=True)
    parser.add_argument("--verify", metavar="REPORT_SHA256")
    args = parser.parse_args()
    os.umask(0o077)
    if args.verify is None:
        args.report.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if args.report.is_symlink() or args.report.exists():
            parser.exit(1, "refusing to replace an attempt\n")
    try:
        if args.verify is not None:
            require(args.report.is_file() and not args.report.is_symlink() and
                    study.sha(args.report) == args.verify, "wrong report pin")
        report = run(args)
        if args.verify is not None:
            require(args.report.read_bytes() == study.canonical(report)+b"\n", "report mismatch")
        else:
            write_lock(args.report, report, private=True)
    except (ValueError, EOFError, gzip.BadGzipFile, zlib.error, OSError, RuntimeError,
            subprocess.SubprocessError) as exc:
        invalid = isinstance(exc, (ValueError, EOFError, gzip.BadGzipFile, zlib.error))
        status = "invalid" if invalid else "infrastructure_failure"
        if args.verify is None and not args.report.exists():
            write_lock(args.report, dict(schema=1, status=status, frames=args.frames, day=args.day,
                       source_pin=args.pin, reason=str(exc) if invalid else type(exc).__name__), private=True)
        parser.exit(1, f"{status}: {exc}\n")
    print(study.sha(args.report))


if __name__ == "__main__":
    main()
