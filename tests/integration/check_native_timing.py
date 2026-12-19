"""Check calibration design and arithmetic independently of wall-clock performance."""

import csv
import io
import math
import statistics
import subprocess
import sys


TYPES = "AFECXDU"
FEATURES = "FECXU"
COST_FIELDS = ("A_plus_D_ns", "F_plus_D_ns", "E_ns", "C_ns", "X_ns", "U_ns")
EXPECTED_HOLDOUTS = {"M": [341, 171, 512, 512, 256, 512, 256],
                     "V": [204, 308, 128, 341, 103, 512, 384]}


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def check_measurement(row, symbols):
    jobs = int(row["jobs"])
    counts = [int(row[message]) for message in TYPES]
    median = float(row["active_median_ns"])
    lower = float(row["active_min_ns"])
    upper = float(row["active_max_ns"])
    require(sum(counts) == jobs and jobs > 0 and int(row["samples"]) == 9, "bad sample inventory")
    require(0 <= lower <= median <= upper < math.inf, "invalid active timing bounds")
    require(int(row["initialized_orders"]) == 2 * symbols, "mixed paths must start at the same live-order count")
    require(int(row["A"]) + int(row["F"]) == int(row["D"]), "unbalanced training or evaluation lifecycles")
    for key in ("clock_min_step_ns", "empty_median_ns"):
        require(0 <= float(row[key]) < math.inf, f"invalid {key}")
    require(math.isclose(float(row["median_ns_per_job"]), median / jobs), "incorrect normalization")


def check_symbols(rows, symbols):
    subset = [row for row in rows if int(row["symbols"]) == symbols]
    require(len(subset) == 34, "expected a full factorial fit and two holdouts")
    medians = {}
    holdouts = {}
    for row in subset:
        check_measurement(row, symbols)
        if row["split"] == "train":
            design = int(row["training_design"])
            require(row["type"] == "T" and 0 <= design < 32 and design not in medians,
                    "bad or duplicate training design")
            require(int(row["D"]) == 2048, "training cycle count changed")
            for index, message in enumerate(FEATURES):
                expected = 1536 if design & (1 << index) else 512
                require(int(row[message]) == expected, f"wrong exposure for {message} in design {design}")
            require(not row["predicted_ns"] and all(not row[key] for key in COST_FIELDS),
                    "training design unexpectedly carries a prediction")
            medians[design] = float(row["active_median_ns"]) / 2048
        else:
            label = row["type"]
            require(row["split"] == "holdout" and label in EXPECTED_HOLDOUTS and label not in holdouts,
                    "unexpected holdout")
            require(not row["training_design"], "holdout appears in training design")
            require([int(row[message]) for message in TYPES] == EXPECTED_HOLDOUTS[label],
                    "incorrect held-back mix")
            holdouts[label] = row
    require(set(medians) == set(range(32)) and set(holdouts) == set(EXPECTED_HOLDOUTS), "incomplete fit or holdout set")

    # Compute the effects as averages of matched design pairs. Each pair
    # differs by one feature share, and the held-back timings never enter.
    effects = []
    for index in range(len(FEATURES)):
        bit = 1 << index
        half_differences = [medians[design | bit] - medians[design] for design in medians if not design & bit]
        effects.append(2 * statistics.fmean(half_differences))
    add_delete = statistics.fmean(medians.values()) - sum(effects) / 2
    coefficients = [add_delete, add_delete + effects[0], *effects[1:]]

    for row in holdouts.values():
        for field, expected in zip(COST_FIELDS, coefficients):
            require(math.isclose(float(row[field]), expected, abs_tol=1e-9), f"incorrect fitted coefficient {field}")
            require((float(row[field]) > 0) == (expected > 0), "inconsistent coefficient sign")
        predicted = sum(cost * int(row[message]) for cost, message in zip(coefficients, "AFECXU"))
        observed = float(row["active_median_ns"])
        if observed > 0 and min(float(row[field]) for field in COST_FIELDS) > 0:
            require(math.isclose(float(row["predicted_ns"]), predicted), "incorrect prediction")
            error = abs(predicted - observed) / observed
            require(math.isclose(float(row["relative_error"]), error, abs_tol=1e-12), "incorrect held-back error")
            require(row["synthetic_20pct_check"] == ("within" if error <= 0.20 else "outside"),
                    "incorrect threshold result")
        else:
            require(not row["predicted_ns"] and not row["relative_error"]
                    and row["synthetic_20pct_check"] == "unresolved",
                    "unusable fit must not report a prediction")


def main():
    output = subprocess.run([sys.argv[1]], check=True, capture_output=True, text=True)
    rows = list(csv.DictReader(io.StringIO(output.stdout)))
    require(len(rows) == 68 and all(None not in row and all(value is not None for value in row.values()) for row in rows),
            "invalid calibration receipt size or record width")
    for symbols in (1, 64):
        check_symbols(rows, symbols)


if __name__ == "__main__":
    main()
