"""Fit order-update costs on earlier archive timing blocks and check later blocks."""

import argparse
import csv
import json
import math
from pathlib import Path

import numpy as np


TYPES = "AFECXDU"


def load_blocks(rows):
    blocks = []
    previous = 0
    for row in rows:
        first, last = (int(row[key]) for key in ("first_ordinal", "last_ordinal"))
        counts = [int(row[message]) for message in TYPES]
        observed = float(row["active_median_ns"])
        if first <= previous or last < first:
            raise ValueError("archive timing blocks overlap or are out of source order")
        if any(count < 0 for count in counts) or sum(counts) != int(row["jobs"]) or not sum(counts):
            raise ValueError("archive timing block job counts do not reconcile")
        if not math.isfinite(observed) or observed <= 0:
            raise ValueError("archive timing block has an invalid median")
        blocks.append((first, last, counts, observed))
        previous = last
    return blocks


def evaluate(rows, training_blocks):
    blocks = load_blocks(rows)
    if not len(TYPES) <= training_blocks < len(blocks):
        raise ValueError("need at least seven training blocks followed by a holdout")
    training = blocks[:training_blocks]
    design = np.array([block[2] for block in training], dtype=float)
    measured = np.array([block[3] for block in training])
    costs, _, rank, _ = np.linalg.lstsq(design, measured, rcond=None)
    reports = [{"first_ordinal": first, "last_ordinal": last, "jobs": sum(counts), "observed_ns": observed}
               for first, last, counts, observed in blocks[training_blocks:]]
    result = {"training_blocks": training_blocks, "training_rank": int(rank), "holdout": reports}
    if rank != len(TYPES) or not np.isfinite(costs).all() or (costs <= 0).any():
        return {**result, "status": "unresolved", "reason": "training fit is rank-deficient or has nonpositive costs"}

    for report, (_, _, counts, observed) in zip(reports, blocks[training_blocks:]):
        predicted = float(np.dot(costs, counts))
        error = abs(predicted - observed) / observed
        report.update(predicted_ns=predicted, relative_error=error, within_20pct=error <= 0.20)
    return {**result, "costs_ns": dict(zip(TYPES, costs.tolist())),
            "status": "within" if all(block["within_20pct"] for block in reports) else "outside"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("timings", type=Path)
    parser.add_argument("--training-blocks", type=int, required=True)
    args = parser.parse_args()
    try:
        with args.timings.open(newline="") as source:
            result = evaluate(csv.DictReader(source), args.training_blocks)
        print(json.dumps(result, sort_keys=True, allow_nan=False))
    except (OSError, KeyError, ValueError, np.linalg.LinAlgError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
