"""Replay private quote lifetimes from verified WSELOB-2017 order tables."""

import argparse
import hashlib
import os
import subprocess
import tempfile
from datetime import date, datetime, time
from pathlib import Path

from warsaw_owner_maps import DATASET_DOI, FIELDS, ORDER_FILES, VENUE, WARSAW, open_stock, read_stock_session

REPLAY_FIELDS = (*FIELDS, "order_date", "order_id", "side", "price", "price_level", "volume")
WINDOW_START = time(10)
WINDOW_END = time(16)


def window_ns(day, boundary):
    return int(datetime.combine(day, boundary, WARSAW).timestamp()) * 1_000_000_000


def replay_session(executable, archive, path, instrument, day, symbol, sha256, destination, scratch):
    begin = window_ns(day, WINDOW_START)
    end = window_ns(day, WINDOW_END)
    with tempfile.TemporaryFile(dir=scratch) as source:
        def write_rows(rows):
            lines = (
                f"{when}\t{action.decode('ascii')}\t{order_date}\t{order_id}\t{side}\t{price}\t{scale}\t{volume}\n"
                for _, when, action, order_date, order_id, side, price, scale, volume in rows.tolist()
            )
            source.write("".join(lines).encode("ascii"))

        counts = read_stock_session(archive, path, instrument, day, fields=REPLAY_FIELDS, consume_rows=write_rows)
        source.seek(0)
        destination.write(f"session\t{day.isoformat()}\t{symbol}\t{sha256}\t{begin}\t{end}\n".encode("ascii"))
        for action, count in sorted(counts.items()):
            destination.write(f"action\t{action}\t{count}\n".encode("ascii"))
        result = subprocess.run([executable, str(begin), str(end)], stdin=source, stdout=destination,
                                stderr=subprocess.PIPE, text=True)
        if result.returncode:
            detail = result.stderr.strip() or f"engine exited with status {result.returncode}"
            raise ValueError(f"{path.name}, {day}: {detail}")


def replay(executable, data, dates, output):
    dates = sorted(dates)
    if not dates or len(set(dates)) != len(dates) or any(day.year != 2017 for day in dates):
        raise ValueError("supply distinct WSELOB-2017 replay dates")
    executable = executable.resolve()
    with tempfile.TemporaryDirectory(dir=output.parent) as scratch:
        staging = Path(scratch) / "quotes.tsv"
        with staging.open("w+b", buffering=0) as destination:
            staging.chmod(0o600)
            destination.write(
                f"ticktangle_warsaw_quote_ledger\t1\ndataset_doi\t{DATASET_DOI}\nvenue\t{VENUE}\n"
                "price_ticks_per_pln\t10000\n".encode("ascii")
            )
            for symbol, (instrument, sha256) in sorted(ORDER_FILES.items()):
                path = data / f"{symbol}_lob_2017_zlib.h5"
                with open_stock(path, sha256) as archive:
                    for day in dates:
                        replay_session(executable, archive, path, instrument, day, symbol, sha256, destination, scratch)

            destination.seek(0)
            sha256 = hashlib.sha256()
            for block in iter(lambda: destination.read(1024 * 1024), b""):
                sha256.update(block)
            destination.write(f"ledger_sha256\t{sha256.hexdigest()}\n".encode("ascii"))
        os.link(staging, output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path, help="built warsaw_quote_replay executable")
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--replay-date", action="append", type=date.fromisoformat, required=True)
    parser.add_argument("--output", type=Path, required=True, help="fresh private ledger path under an ignored directory")
    args = parser.parse_args()
    try:
        replay(args.executable, args.data, args.replay_date, args.output)
    except (ImportError, OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
