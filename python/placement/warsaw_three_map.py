"""Freeze a Warsaw three-map comparison, then replay exactly the pinned calendar."""

import argparse
import hashlib
import json
import platform
import re
import tempfile
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from statistics import mean, median

import h5py
import numpy as np

from warsaw_validation import reconcile_day, require
import warsaw_interference as interference
import warsaw_owner_maps as source
import warsaw_quote_replay as replay
from lock_maps import canonical, digest, write_lock
from warsaw_held_out import fifo_waits, validate_lock, validate_training_lock
from warsaw_quote_misses import (TIE_ORDERS, join_day, open_stocks, read_ledger, replay_costs,
                                 shared_finishes, worker_queues)

TRAIN = [date(2017, 1, day) for day in range(9, 14)]
EXPLORATION_END = date(2017, 1, 20)
METHODS = ("cpu", "hash", "interference")
PAIRS = (("cpu", "hash"), ("interference", "cpu"), ("interference", "hash"))
COSTS = replay_costs(True)
PRIMARY = (TIE_ORDERS[0], source.MODEL_COST_NS, 2)


REGISTERED_SOURCES = digest(source.ORDER_FILES)
MODULES = ("receipt", "baselines", "lock_maps", "warsaw_owner_maps", "warsaw_held_out", "warsaw_quote_replay",
           "warsaw_quote_misses", "warsaw_interference", "warsaw_three_map", "warsaw_validation")
SETTINGS = {f"{tie}/{cost}/{workers}":(workers,cost) for tie in TIE_ORDERS
            for workers in source.WORKER_COUNTS for cost in COSTS}


def projection(day, inputs):
    """Identify an equivalent modeled session even after date relabeling."""
    require(set(inputs)==set(source.ORDER_FILES), "missing session input")
    start = replay.window_ns(day, replay.WINDOW_START)
    sha = hashlib.sha256(b"warsaw-job-projection-v1\n")
    for symbol,row in sorted(inputs.items()):
        sha.update(canonical([symbol,len(row.arrivals),len(row.barriers)]))
        for array in (row.arrivals-start,row.source_rows,row.barriers,row.deadlines-start):
            sha.update(np.asarray(array,dtype="<i8").tobytes())
    return sha.hexdigest()


def training_streams(args):
    labels,sections,_ = read_ledger(args.training_ledger)
    require(labels==TRAIN,"wrong training dates")
    streams = {}
    with open_stocks(args.data) as stocks:
        for day in labels:
            daily = {s:sections[day,s] for s in stocks}
            streams[str(day)] = projection(day,join_day(stocks,day,daily))
    return streams


def common_dates(directory):
    """Read only root names. This does not verify table contents or exposure history."""
    common = None
    for symbol in source.ORDER_FILES:
        with h5py.File(directory / f"{symbol}_lob_2017_zlib.h5", "r") as archive:
            dates = {datetime.strptime(key, "d%Y%m%d").date() for key in archive.keys()
                     if re.fullmatch(r"d2017[0-9]{4}", key)}
        common = dates if common is None else common & dates
    return sorted(common)


def unique_keys(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON key")
    return result


def load(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique_keys)


def pinned(path, pin_path):
    record = load(path)
    pin = pin_path.read_text(encoding="ascii").strip()
    if record.get("lock_sha256") != pin or digest(
            {key: value for key, value in record.items() if key != "lock_sha256"}) != pin:
        raise ValueError(f"{path.name} does not match its recorded pin")
    return record


def calendar_dates(calendar):
    if (set(calendar) != {"schema", "scope", "evaluation_dates", "excluded_dates",
                          "authorization_reference", "exposure_review_reference"} or
            type(calendar["schema"]) is not int or calendar["schema"] != 1 or
            calendar["scope"] != "warsaw_three_map" or
            any(not isinstance(calendar[key], str) or not calendar[key].strip()
                for key in ("authorization_reference", "exposure_review_reference"))):
        raise ValueError("require a Warsaw calendar with authorization and exposure review references")

    def parse(key):
        days = [date.fromisoformat(label) for label in calendar[key]]
        if (calendar[key] != [d.isoformat() for d in sorted(set(days))] or
                any(d.year != 2017 for d in days)):
            raise ValueError("require sorted distinct canonical 2017 dates")
        return days

    dates, excluded = parse("evaluation_dates"), parse("excluded_dates")
    if not dates or dates[0] <= EXPLORATION_END or set(dates).intersection(excluded):
        raise ValueError("require dates after training and prior exploration, outside all exclusions")
    return dates


def file_digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            sha.update(block)
    return sha.hexdigest()


def read_maps(args, dates):
    baseline = pinned(args.baseline, args.baseline_pin)
    candidate = pinned(args.interference, args.interference_pin)
    pin = baseline["lock_sha256"]
    if validate_training_lock(baseline, pin) != TRAIN:
        raise ValueError("require the original Warsaw training week")
    validate_lock(baseline, pin, dates)
    training, _, ledger_pin = read_ledger(args.training_ledger)
    if training != TRAIN:
        raise ValueError("incorrect training ledger dates")
    metadata = {"schema": 1, "scope": "warsaw_interference_fit", "venue": source.VENUE,
                "dataset_doi": source.DATASET_DOI, "baseline_lock_sha256": pin,
                "training_dates": [d.isoformat() for d in TRAIN], "training_ledger_sha256": ledger_pin,
                "costs_ns": list(COSTS), "delay_cost_ns": source.MODEL_COST_NS, "tie_orders": list(TIE_ORDERS),
                "objective": ["recoverable", "added_ns", "peak_jobs", "sorted_groups"]}
    if canonical({k: v for k, v in candidate.items() if k not in ("fits", "lock_sha256")}) != canonical(metadata):
        raise ValueError("incompatible interference lock or training provenance")
    if set(candidate["fits"]) != set(baseline["fits"]):
        raise ValueError("incompatible worker counts")
    maps = {}
    for workers in source.WORKER_COUNTS:
        fit = candidate["fits"][str(workers)]
        owners = fit["maps"]["interference"]
        if (set(fit["maps"]) != {"interference"} or set(owners) != set(source.ORDER_FILES) or
                fit["owner_sha256"] != {"interference": digest(owners)} or
                any(type(w) is not int for w in owners.values()) or set(owners.values()) != set(range(workers))):
            raise ValueError("invalid interference owner map")
        maps[workers] = {**baseline["fits"][str(workers)]["maps"], **fit["maps"]}

    return baseline, candidate, maps, ledger_pin


def prepare(args):
    calendar = load(args.calendar)
    dates = calendar_dates(calendar)
    baseline, candidate, maps, ledger_pin = read_maps(args, dates)
    pin = baseline["lock_sha256"]
    saved = None if args.command=="freeze" else pinned(args.precommit, args.precommit_pin)
    streams = training_streams(args) if saved is None else saved["training_streams"]
    require(set(streams)==set(map(str,TRAIN)) and len(set(streams.values()))==len(TRAIN)
            and all(re.fullmatch("[0-9a-f]{64}",v) for v in streams.values()),"invalid or repeated training projection")
    body = {"schema": 2, "scope": "warsaw_three_map_precommit", "calendar": calendar,
            "training_streams": streams, "maps_sha256": digest(maps),
            "input_kind": "historical_model" if digest(source.ORDER_FILES)==REGISTERED_SOURCES else "synthetic",
            "baseline_lock_sha256": pin, "interference_lock_sha256": candidate["lock_sha256"],
            "training_ledger_sha256": ledger_pin, "training_dates": baseline["training_dates"],
            "venue": source.VENUE, "dataset_doi": source.DATASET_DOI, "sources": source.ORDER_FILES,
            "workers": list(source.WORKER_COUNTS), "tie_orders": list(TIE_ORDERS), "costs_ns": list(COSTS),
            "primary_setting": PRIMARY, "pairs": PAIRS, "window": [str(replay.WINDOW_START), str(replay.WINDOW_END)],
            "zone": source.WARSAW.key, "executable_sha256": file_digest(args.executable),
            "code_sha256": {name: file_digest(Path(__file__).with_name(name + ".py")) for name in MODULES},
            "runtime": [platform.python_version(), np.__version__, h5py.__version__, h5py.version.hdf5_version]}
    precommit = {**body, "lock_sha256": digest(body)}
    if args.command == "freeze":
        # The first eligible sessions after exploration are fixed by the reviewed exclusions.
        excluded = set(map(date.fromisoformat, calendar["excluded_dates"]))
        available = [d for d in common_dates(args.data) if d > EXPLORATION_END and d not in excluded]
        if dates != available[:len(dates)]:
            raise ValueError("calendar skips an available date without a reviewed exclusion")
        # Prove the entire lock schema, scores and deterministic maps on training only.
        if canonical(source.fit_warsaw_maps(args.data, TRAIN)) != canonical(baseline):
            raise ValueError("baseline lock does not reproduce on training")
        with tempfile.TemporaryDirectory() as scratch:
            regenerated = Path(scratch) / "training.tsv"
            replay.replay(args.executable, args.data, TRAIN, regenerated)
            if file_digest(regenerated) != file_digest(args.training_ledger):
                raise ValueError("training ledger does not reproduce")
            rebuilt = interference.fit(args.data, baseline, pin, regenerated)
            if canonical(rebuilt) != canonical(candidate):
                raise ValueError("interference lock does not reproduce on training")
    elif canonical(saved) != canonical(precommit):
        raise ValueError("calendar or fixed inputs differ from precommit")
    return precommit, dates, maps


def counts(row, section, isolated, finishes):
    """One set of version positions for every arm, including pairwise transitions."""
    arrival, due = row.arrivals[row.barriers], row.deadlines
    intrinsic = isolated >= due
    own_useful = np.maximum(due - isolated, 0)
    result = Counter(jobs=row.arrivals.size, window_jobs=section["window_jobs"], eligible=due.size,
                     censored=sum(section["censored"].values()), intrinsic=int(intrinsic.sum()),
                     lifetime_ns=int((due - arrival).sum()), isolated_useful_ns=int(own_useful.sum()))
    recoverable = {}
    for method in METHODS:
        finish = finishes[method]
        if finish.shape != due.shape or np.any(finish < isolated):
            raise ValueError("unpaired finish or finish before isolation")
        expired = finish >= due
        recoverable[method] = expired & ~intrinsic
        useful = np.maximum(due - finish, 0)
        result.update({method + "_expired": int(expired.sum()),
                       method + "_recoverable": int(recoverable[method].sum()),
                       method + "_latency_ns": int((finish - arrival).sum()),
                       method + "_added_delay_ns": int((finish - isolated).sum()),
                       method + "_useful_ns": int(useful.sum()),
                       method + "_extra_lost_ns": int((own_useful - useful).sum())})
    for method, baseline in PAIRS:
        key = method + "_vs_" + baseline
        a, b = recoverable[method], recoverable[baseline]
        result[key + "_rescues"] = int((b & ~a).sum())
        result[key + "_harms"] = int((a & ~b).sum())
    return result


def summarize(row):
    n = row["eligible"]
    result = dict(row)
    for method in METHODS:
        misses = row[method + "_recoverable"]
        if row[method + "_expired"] != row["intrinsic"] + misses:
            raise ValueError("miss decomposition failed")
        result[method + "_per_10000"] = 10000 * misses / n if n else None
        result[method + "_extra_lost_fraction"] = row[method + "_extra_lost_ns"] / row["lifetime_ns"] if n else None
        result[method + "_mean_added_delay_ns"] = row[method + "_added_delay_ns"] / n if n else None
    for method, baseline in PAIRS:
        key = method + "_vs_" + baseline
        improvement = row[key + "_rescues"] - row[key + "_harms"]
        base = row[baseline + "_recoverable"]
        if improvement != base - row[method + "_recoverable"]:
            raise ValueError("paired transitions disagree with misses")
        result[key + "_per_10000"] = 10000 * improvement / n if n else None
        result[key + "_relative_reduction"] = improvement / base if base else None
    return result


def compare(inputs, sections, maps):
    arrivals = {s: row.arrivals for s, row in inputs.items()}
    barriers = {s: row.barriers for s, row in inputs.items()}
    results = {}
    for tie in TIE_ORDERS:
        for workers, assignments in maps.items():
            queues = {m: worker_queues(arrivals, barriers, assignments[m], workers, tie == TIE_ORDERS[1])
                      for m in METHODS}
            for cost in COSTS:
                finishes = {m: shared_finishes(queues[m], cost) for m in METHODS}
                total, stocks = Counter(), {}
                for s, row in inputs.items():
                    own = (row.arrivals + fifo_waits(row.arrivals, cost))[row.barriers] + cost
                    arms = {m: finishes[m][s] for m in METHODS}
                    if workers == 1 and any(not np.array_equal(f, arms["cpu"]) for f in arms.values()):
                        raise ValueError("one-worker control disagreement")
                    values = counts(row, sections[s], own, arms)
                    stocks[s] = summarize(values)
                    total.update(values)
                results[f"{tie}/{cost}/{workers}"] = dict(total=summarize(total), symbols=stocks)
    return results


def evaluate(args, plan, dates, maps):
    require(args.command=="evaluate","evaluation requires an independent precommit")
    def check_binding():
        fixed, expected, frozen = prepare(args)
        require(canonical(fixed)==canonical(plan) and dates==expected and canonical(maps)==canonical(frozen)
                and digest(maps)==plan["maps_sha256"], "assignments or calendar differ from freeze")
    check_binding()
    sessions = {}
    seen = set(plan["training_streams"].values())
    for day in dates:
        try:
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp)/"ledger"
                replay.replay(args.executable, args.data, [day], path)
                actual, sections, pin = read_ledger(path)
                if actual != [day]:
                    raise ValueError("unexpected evaluation date")
                daily = {s: sections[day, s] for s in source.ORDER_FILES}
                with open_stocks(args.data) as stocks:
                    inputs = join_day(stocks, day, daily)
                identity = projection(day,inputs)
                require(identity not in seen,"repeated modeled session across training or evaluation dates")
                seen.add(identity)
                comparisons = compare(inputs, daily, maps)
                reconcile_day(comparisons,source.ORDER_FILES,METHODS,PAIRS,SETTINGS,summarize)
                sessions[str(day)] = dict(ledger_sha256=pin, projection_sha256=identity, comparisons=comparisons,
                                          status="valid" if all(r["total"]["eligible"] for r in comparisons.values())
                                          else "zero_exposure")
        except Exception as error:
            sessions[str(day)] = dict(status="invalid", reason=f"{type(error).__name__}: {error}")
    binding_error = None
    try:
        check_binding()
    except Exception as error:
        binding_error = f"{type(error).__name__}: {error}"
    summary = paired_summary(sessions, dates) if binding_error is None else None
    body = dict(schema=2, scope="warsaw_three_map_model", precommit_sha256=plan["lock_sha256"],
                input_kind=plan["input_kind"], binding_error=binding_error,
                sessions=sessions, effects_per_10000=summary or None)
    return dict(body, report_sha256=digest(body))


def paired_summary(sessions, dates):
    summary = {}
    require(sessions and sorted(sessions)==list(map(str,dates)), "missing or extra calendar date")
    for day in sessions.values():
        if day["status"] in ("valid","zero_exposure"):
            rows = day["comparisons"]
            reconcile_day(rows,source.ORDER_FILES,METHODS,PAIRS,SETTINGS,summarize)
            require((day["status"]=="valid")==bool(next(iter(rows.values()))["total"]["eligible"]),
                    "incorrect exposure status")
        else:
            require(day["status"]=="invalid" and day.get("reason"),"unexplained failure")
    if all(s["status"] == "valid" for s in sessions.values()):
        for key in next(iter(sessions.values()))["comparisons"]:
            rows = [s["comparisons"][key]["total"] for s in sessions.values()]
            summary[key] = {}
            for a, b in PAIRS:
                label = a+"_vs_"+b
                effects = [r[label+"_per_10000"] for r in rows]
                net = sum(r[label+"_rescues"]-r[label+"_harms"] for r in rows)
                summary[key][label] = dict(equal_day=mean(effects), median=median(effects),
                                           range=[min(effects), max(effects)],
                                           pooled=10000*net/sum(r["eligible"] for r in rows))
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["freeze", "evaluate"])
    for name in ("data", "executable", "baseline", "baseline-pin", "interference", "interference-pin",
                 "training-ledger", "calendar", "output", "precommit", "precommit-pin"):
        parser.add_argument("--"+name, type=Path, required=not name.startswith("precommit"))
    args = parser.parse_args()
    if args.command == "evaluate" and not (args.precommit and args.precommit_pin):
        parser.error("evaluation requires the frozen precommit and independent pin")
    if args.output.exists():
        parser.error("use a fresh private output path")
    try:
        plan, dates, maps = prepare(args)
        result = plan if args.command == "freeze" else evaluate(args, plan, dates, maps)
    except Exception as error:
        failure = dict(schema=1, scope="warsaw_three_map_failure", command=args.command,
                       status="invalid", reason=f"{type(error).__name__}: {error}")
        write_lock(args.output, failure, private=True)
        parser.exit(1, "invalid Warsaw attempt retained\n")
    write_lock(args.output, result, private=True)
    if args.command == "evaluate" and result["effects_per_10000"] is None:
        parser.exit(1, "incomplete comparison retained\n")


if __name__ == "__main__":
    main()
