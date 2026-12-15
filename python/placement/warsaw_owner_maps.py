"""Fit private CPU and stable-hash owner maps from WSELOB-2017 order messages."""

import argparse
import hashlib
from collections import Counter
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from baselines import pack, stable_owner
from lock_maps import digest, write_lock

DATASET_DOI = "10.17632/3g4mhdp899.1"
VENUE = "XWAR"
WARSAW = ZoneInfo("Europe/Warsaw")
ORDER_FILES = {
    "KGHM": (10783, "0246f994b42af04c65deb38f28f64988b7b6fa71d0fb83e41bda8487afff4c5c"),
    "PEKAO": (11322, "3c418a55a492ebe2e39c8513cd7fc7e3e6827dc1a176af09fdcaad9f3485bae6"),
    "PKNORLEN": (11319, "5b8f394144b8a3dace3e08bb2b4228d63231a12ae21f5f27aa662a8d09f3fa40"),
    "PKOBP": (11314, "ecf94a905b04836442c9124c7f7d7edc5b7d98e7236ca4026f0ec37b9407407e"),
    "PZU": (10735, "4ca8f7c136c940d71b271cc427d641c3881857e01b43555792d484d9eb2f4b8c"),
}
UPDATE_ACTIONS = ("A", "D", "M", "Y")
RESET = "F"
FIELDS = ("symbol_idx", "time", "action_type")
CHUNK_ROWS = 65_536
MODEL_COST_NS = 300
SEED = 1729
WORKER_COUNTS = (1, 2, 4)


def midnight_ns(day):
    return int(datetime.combine(day, time.min, WARSAW).timestamp()) * 1_000_000_000


def read_session(table, day, instrument, *, update_times=None, fields=FIELDS, consume_rows=None):
    import numpy as np

    schema = table.dtype.fields or {}
    if table.ndim != 1 or not len(table) or not set(fields).issubset(schema):
        raise ValueError("missing fields or empty order table")
    if (any(schema[name][0].kind not in "iu" for name in fields if name != "action_type") or
            schema["action_type"][0].kind != "S"):
        raise ValueError("invalid order table field types")

    first_ns, end_ns = midnight_ns(day), midnight_ns(day + timedelta(days=1))
    previous_ns = first_ns
    counts = Counter()
    columns = table.fields(fields)
    reset_byte = RESET.encode("ascii")
    for offset in range(0, len(table), CHUNK_ROWS):
        rows = columns[offset:offset + CHUNK_ROWS]
        timestamps = rows["time"]
        actions = rows["action_type"]
        if offset == 0 and actions[0] != reset_byte:
            raise ValueError("session must begin with an explicit book reset")
        last_ns = int(timestamps[-1])
        if (int(timestamps[0]) < previous_ns or last_ns >= end_ns or
                np.any(timestamps[1:] < timestamps[:-1])):
            raise ValueError("order timestamps are out of source order or outside the Warsaw session date")
        if not np.all(rows["symbol_idx"] == instrument):
            raise ValueError("order table contains an unexpected instrument")
        for action, count in zip(*np.unique(actions, return_counts=True)):
            action = action.decode("ascii")
            if action not in (*UPDATE_ACTIONS, RESET):
                raise ValueError(f"unsupported Warsaw order action {action!r}")
            counts[action] += int(count)
        if update_times is not None:
            update_times.append(timestamps[actions != reset_byte].astype(np.int64, copy=False))
        if consume_rows is not None:
            consume_rows(rows)
        previous_ns = last_ns

    if not any(counts[action] for action in UPDATE_ACTIONS):
        raise ValueError("session contains no order updates")
    return dict(counts)


@contextmanager
def open_stock(path, expected_hash):
    import h5py

    with path.open("rb") as source:
        sha256 = hashlib.sha256()
        for block in iter(lambda: source.read(1024 * 1024), b""):
            sha256.update(block)
        if sha256.hexdigest() != expected_hash:
            raise ValueError(f"{path.name}: SHA-256 does not match WSELOB-2017 input")
        source.seek(0)
        with h5py.File(source, "r") as archive:
            yield archive


def read_stock_session(archive, path, instrument, day, *, update_times=None, fields=FIELDS, consume_rows=None):
    import h5py

    key = f"d{day:%Y%m%d}/table"
    try:
        table = archive.get(key)
        if table is None:
            raise ValueError("missing order table")
        if not isinstance(table, h5py.Dataset):
            raise ValueError("expected an HDF5 order table")
        return read_session(table, day, instrument, update_times=update_times, fields=fields, consume_rows=consume_rows)
    except (OSError, ValueError) as error:
        raise ValueError(f"{path.name}, {day}: {error}") from error


def read_stock(directory, symbol, instrument, expected_hash, dates):
    path = directory / f"{symbol}_lob_2017_zlib.h5"
    with open_stock(path, expected_hash) as archive:
        sessions = {day.isoformat(): read_stock_session(archive, path, instrument, day) for day in dates}
    return {"sha256": expected_hash, "sessions": sessions}


def fit_warsaw_maps(directory, dates):
    dates = sorted(dates)
    if not dates or len(set(dates)) != len(dates) or any(day.year != 2017 for day in dates):
        raise ValueError("supply distinct WSELOB-2017 training dates")

    stocks = {}
    features = {}
    for symbol, (instrument, expected_hash) in ORDER_FILES.items():
        stock = read_stock(directory, symbol, instrument, expected_hash, dates)
        stocks[symbol] = stock
        count = sum(actions.get(action, 0) for actions in stock["sessions"].values()
                    for action in UPDATE_ACTIONS)
        features[symbol] = {"count": count, "work_ns": count * MODEL_COST_NS}

    fits = {}
    for workers in WORKER_COUNTS:
        owners = {
            "cpu": pack(features, workers, "work_ns"),
            "hash": {symbol: stable_owner(symbol, SEED, workers, venue=VENUE) for symbol in features},
        }
        fits[str(workers)] = {"maps": owners,
                              "owner_sha256": {method: digest(mapping) for method, mapping in owners.items()}}

    lock = {"schema": 1, "scope": "warsaw_owner_map_fit", "venue": VENUE, "dataset_doi": DATASET_DOI,
            "training_dates": [day.isoformat() for day in dates], "stocks": stocks, "features": features,
            "cost_ns": MODEL_COST_NS, "update_actions": list(UPDATE_ACTIONS), "seed": SEED, "fits": fits}
    return {**lock, "lock_sha256": digest(lock)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True, help="directory of the five publisher order files")
    parser.add_argument("--training-date", action="append", type=date.fromisoformat, required=True)
    parser.add_argument("--output", type=Path, required=True, help="fresh private path under an ignored directory")
    args = parser.parse_args()
    try:
        write_lock(args.output, fit_warsaw_maps(args.data, args.training_date), private=True)
    except (ImportError, OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
