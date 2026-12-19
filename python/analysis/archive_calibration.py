"""Fit order-update costs on earlier archive timing blocks and check later blocks."""

import argparse
import csv
import json
import math
from pathlib import Path

import numpy as np


TYPES = "AFECXDU"
CORE = ("first_ordinal", "last_ordinal", "jobs", "active_median_ns", *TYPES)
METADATA = ("symbols", "initialized_orders", "samples", "active_min_ns", "active_max_ns", "empty_median_ns")


def unsigned(value):
    if isinstance(value, str) and value.isascii() and value.isdecimal():
        value = int(value)
    if type(value) is not int or not 0 <= value < 2**64:
        raise ValueError("expected unsigned 64-bit integer in timing block")
    return value


def duration(value):
    if type(value) not in (float, int, str):
        raise ValueError("missing timing duration")
    result = float(value)
    if not math.isfinite(result) or result < 0:
        raise ValueError("invalid timing duration")
    return result


def load_blocks(rows):
    blocks = []
    previous = 0
    for row in rows:
        if not set(CORE).issubset(row) or None in row:
            raise ValueError("incomplete or malformed timing block")
        first, last = (unsigned(row[key]) for key in ("first_ordinal", "last_ordinal"))
        jobs = unsigned(row["jobs"])
        counts = [unsigned(row[message]) for message in TYPES]
        observed = duration(row["active_median_ns"])
        if first <= previous or last < first:
            raise ValueError("archive timing blocks overlap or are out of source order")
        if not jobs or sum(counts) != jobs:
            raise ValueError("archive timing block job counts do not reconcile")
        if jobs > last - first + 1 or (jobs == 1 and last != first):
            raise ValueError("archive timing job count is impossible for the source ordinal span")
        if observed <= 0:
            raise ValueError("archive timing block has an invalid median")
        # In-memory fixtures may supply the minimal design. Exported blocks
        # must include the complete timing and initialization diagnostics.
        if any(key in row for key in METADATA):
            if not set(METADATA).issubset(row):
                raise ValueError("incomplete timing metadata")
            if not 1 <= unsigned(row["symbols"]) <= min(jobs, 65535) or unsigned(row["samples"]) != 9:
                raise ValueError("invalid symbol or sample count")
            unsigned(row["initialized_orders"])
            duration(row["empty_median_ns"])
            if not duration(row["active_min_ns"]) <= observed <= duration(row["active_max_ns"]):
                raise ValueError("inconsistent timing range")
        blocks.append((first, last, counts, observed))
        previous = last
    return blocks


def evaluate(rows, training_blocks, expected_blocks=None):
    blocks = load_blocks(rows)
    if expected_blocks is not None and len(blocks) != expected_blocks:
        raise ValueError("unexpected archive timing block count")
    if type(training_blocks) is not int or not len(TYPES) <= training_blocks < len(blocks):
        raise ValueError("need at least seven training blocks followed by a holdout")
    training = blocks[:training_blocks]
    design = np.array([block[2] for block in training], dtype=float)
    measured = np.array([block[3] for block in training])
    costs, _, rank, _ = np.linalg.lstsq(design, measured, rcond=None)
    reports = [{"first_ordinal": first, "last_ordinal": last, "jobs": sum(counts), "observed_ns": observed}
               for first, last, counts, observed in blocks[training_blocks:]]
    result = {"training_blocks": training_blocks, "training_rank": int(rank), "holdout": reports}
    if rank != len(TYPES):
        return {**result, "status": "unresolved", "reason": "rank-deficient training design"}
    if not np.isfinite(costs).all() or (costs <= 0).any():
        return {**result, "status": "unresolved", "reason": "nonfinite or nonpositive training costs"}

    predictions = []
    for _, _, counts, observed in blocks[training_blocks:]:
        predicted = float(np.dot(costs, counts))
        error = abs(predicted - observed) / observed
        if not math.isfinite(predicted) or predicted <= 0 or not math.isfinite(error):
            return {**result, "status": "unresolved", "reason": "invalid prediction or error"}
        predictions.append((predicted, error))
    for report, (predicted, error) in zip(reports, predictions):
        report.update(predicted_ns=predicted, relative_error=error, within_20pct=error <= 0.20)
    return {**result, "costs_ns": dict(zip(TYPES, costs.tolist())),
            "status": "within" if all(block["within_20pct"] for block in reports) else "outside"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("timings", type=Path)
    parser.add_argument("--training-blocks", type=int, required=True)
    parser.add_argument("--expected-blocks", type=int, help="independently expected number of exported blocks")
    args = parser.parse_args()
    try:
        with args.timings.open(newline="") as source:
            rows = csv.DictReader(source, strict=True)
            fields = rows.fieldnames or []
            if len(fields) != len(CORE + METADATA) or set(fields) != set(CORE + METADATA):
                raise ValueError("invalid or duplicate archive timing columns")
            result = evaluate(rows, args.training_blocks, args.expected_blocks)
        print(json.dumps(result, sort_keys=True, allow_nan=False), flush=True)
    except (OSError, csv.Error, ValueError, OverflowError, np.linalg.LinAlgError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
