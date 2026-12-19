"""Reconcile the previously explored week only. Never opens a prospective outcome."""
import argparse
from datetime import date
from pathlib import Path

from lock_maps import digest, write_lock
from warsaw_three_map import (compare, file_digest, join_day, load, open_stocks, paired_summary,
                              read_ledger, read_maps, source)

EXPLORED = [date(2017, 1, d) for d in range(16, 21)]


def reconcile(actual, archived):
    fields = {"eligible": "eligible", "censored": "censored", "intrinsic": "intrinsic",
              "cpu_recoverable": "cpu_isolation_recoverable", "hash_recoverable": "hash_isolation_recoverable",
              "cpu_vs_hash_rescues": "rescues", "cpu_vs_hash_harms": "new_harms"}
    for key, row in actual.items():
        tie, cost, workers = key.split("/")
        reference = archived[tie][cost][workers]
        for symbol in [None, *source.ORDER_FILES]:
            new, old = ((row["total"], reference["total"]) if symbol is None else
                        (row["symbols"][symbol], reference["symbols"][symbol]))
            if any(new[k] != old[v] for k, v in fields.items()):
                raise ValueError("baseline counts disagree with earlier report")


def retrospective(args):
    dates, sections, ledger = read_ledger(args.ledger)
    if dates != EXPLORED:
        raise ValueError("require exactly the previously explored week")
    baseline, candidate, maps, training = read_maps(args, dates)
    previous = load(args.reference)
    pin = previous.pop("report_sha256")
    if (digest(previous) != pin or previous["owner_lock_sha256"] != baseline["lock_sha256"]
            or previous["quote_ledger_sha256"] != ledger
            or set(previous["sessions"]) != set(map(str, dates))):
        raise ValueError("previous report, ledger, dates or owner identity mismatch")
    sessions = {}
    with open_stocks(args.data) as stocks:
        for day in dates:
            try:
                daily = {s: sections[day, s] for s in stocks}
                rows = compare(join_day(stocks, day, daily), daily, maps)
                reconcile(rows, previous["sessions"][str(day)]["comparisons"])
                valid = all(r["total"]["eligible"] for r in rows.values())
                sessions[str(day)] = dict(status="valid" if valid else "zero_exposure", comparisons=rows)
            except Exception as error:
                sessions[str(day)] = dict(status="invalid", reason=f"{type(error).__name__}: {error}")
    report = dict(schema=1, scope="warsaw_retrospective_only", previously_explored=True,
                  reference_sha256=pin, ledger_sha256=ledger, training_ledger_sha256=training,
                  baseline_sha256=baseline["lock_sha256"], candidate_sha256=candidate["lock_sha256"],
                  code={p.name: file_digest(p) for p in Path(__file__).parent.glob("*.py")},
                  sessions=sessions, effects_per_10000=paired_summary(sessions, EXPLORED) or None)
    return dict(report, report_sha256=digest(report))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("data", "ledger", "training-ledger", "baseline", "baseline-pin", "interference",
                 "interference-pin", "reference", "output"):
        parser.add_argument("--"+name, type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("fresh output path required")
    result = retrospective(args)
    write_lock(args.output, result, private=True)
    if result["effects_per_10000"] is None:
        parser.exit(1, "incomplete retrospective retained")


if __name__ == "__main__":
    main()
