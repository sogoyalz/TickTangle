"""Check a synthetic receipt independently of wall-clock performance."""

import csv
import io
import math
import subprocess
import sys


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def main():
    output = subprocess.run([sys.argv[1]], check=True, capture_output=True, text=True)
    rows = list(csv.DictReader(io.StringIO(output.stdout)))
    types = "AFECXDU"
    require(len(rows) == 16, "expected one training row per type and two holdouts")

    for symbols in (1, 64):
        subset = [row for row in rows if int(row["symbols"]) == symbols]
        require(len(subset) == 8, "unexpected symbol-group row count")
        fitted = {}
        for row in subset:
            jobs = int(row["jobs"])
            counts = [int(row[type_code]) for type_code in types]
            median = float(row["active_median_ns"])
            lower = float(row["active_min_ns"])
            upper = float(row["active_max_ns"])
            require(sum(counts) == jobs and int(row["samples"]) == 9, "bad sample inventory")
            require(0 <= lower <= median <= upper < math.inf, "invalid active timing bounds")
            for key in ("clock_min_step_ns", "empty_median_ns"):
                require(0 <= float(row[key]) < math.inf, f"invalid {key}")
            require(math.isclose(float(row["median_ns_per_job"]), median / jobs),
                    "incorrect normalization")
            if row["split"] == "train":
                type_code = row["type"]
                require(type_code in types and type_code not in fitted, "bad training type")
                require(jobs == 512 and int(row[type_code]) == jobs, "bad training composition")
                expected_orders = 2 * symbols + (0 if type_code in "AF" else jobs)
                require(int(row["initialized_orders"]) == expected_orders, "bad initial working set")
                require(not row["predicted_ns"], "training row unexpectedly predicted itself")
                fitted[type_code] = median / jobs
        require(set(fitted) == set(types), "missing training types")

        holdout, = [row for row in subset if row["split"] == "holdout"]
        require([int(holdout[t]) for t in types] == [341, 171, 512, 512, 256, 512, 256],
                "incorrect held-back mix")
        require(int(holdout["initialized_orders"]) == 2 * symbols, "bad held-back working set")
        predicted = sum(fitted[t] * int(holdout[t]) for t in types)
        observed = float(holdout["active_median_ns"])
        if observed > 0 and predicted > 0:
            require(math.isclose(float(holdout["predicted_ns"]), predicted), "incorrect prediction")
            error = abs(predicted - observed) / observed
            require(math.isclose(float(holdout["relative_error"]), error, abs_tol=1e-12),
                    "incorrect held-back error")
            require(holdout["synthetic_20pct_check"] == ("within" if error <= 0.20 else "outside"),
                    "incorrect threshold result")
        else:
            require(holdout["synthetic_20pct_check"] == "unresolved", "invalid zero-duration result")


if __name__ == "__main__":
    main()
