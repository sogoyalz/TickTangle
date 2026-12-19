import argparse
import csv
import hashlib
import heapq
import json
from collections import Counter
from contextlib import ExitStack
from itertools import groupby, tee, zip_longest
from pathlib import Path

from inspect_sample import checked_rows, paired_snapshots, verify_sources
from queue_scoring import Job, fifo_completions, score_version


TICKERS = ("AAPL", "AMZN", "GOOG", "INTC", "MSFT")


class SymbolSummary:
    def __init__(self):
        self.rows = 0
        self.events = Counter()
        self.masks = Counter()
        self.group_time = None
        self.group_pair = None
        self.group_completion = None
        self.previous_pair = None
        self.pending_since = None
        self.pending_completion = None
        self.created = 0
        self.completed = 0
        self.censored = 0
        self.min_ticks = None
        self.max_ticks = None
        self.total_ticks = 0
        self.expired = self.intrinsic = self.isolation_recoverable = self.scored = 0

    def observe(self, snapshot, completion):
        self.rows += 1
        if snapshot.source_row != self.rows:
            raise ValueError("source row order changed in merge")
        self.events[snapshot.event] += 1
        self.masks[snapshot.mask] += 1
        if snapshot.time_ticks != self.group_time:
            self.finish_group()
            self.group_time = snapshot.time_ticks
        if snapshot.mask == "valid_snapshot":
            self.group_pair = (snapshot.bid, snapshot.ask)
            self.group_completion = completion
        else:
            self.end_episode()

    def finish_group(self):
        if self.group_pair is None:
            return
        if self.previous_pair is not None and self.previous_pair != self.group_pair:
            if self.pending_since is not None:
                lifetime = self.group_time - self.pending_since
                self.completed += 1
                self.total_ticks += lifetime
                self.min_ticks = lifetime if self.min_ticks is None else min(self.min_ticks, lifetime)
                self.max_ticks = lifetime if self.max_ticks is None else max(self.max_ticks, lifetime)
                if self.pending_completion is not None:
                    score = score_version(self.pending_completion, self.group_time)
                    self.expired += score.expired
                    self.intrinsic += score.intrinsic
                    self.isolation_recoverable += score.isolation_recoverable
                    self.scored += 1
            self.pending_since = self.group_time
            self.pending_completion = self.group_completion
            self.created += 1
        self.previous_pair = self.group_pair
        self.group_pair = None
        self.group_completion = None

    def end_episode(self):
        if self.pending_since is not None:
            self.censored += 1
        self.group_pair = None
        self.group_completion = None
        self.previous_pair = None
        self.pending_since = None
        self.pending_completion = None

    def finish(self, scoring):
        self.finish_group()
        self.end_episode()
        if self.created != self.completed + self.censored:
            raise ValueError("price version counts do not reconcile")
        result = {
            "rows": self.rows,
            "event_counts": dict(self.events),
            "snapshot_masks": dict(self.masks),
            "versions_created": self.created,
            "versions_with_successor": self.completed,
            "versions_censored": self.censored,
            "min_lifetime_ticks": self.min_ticks,
            "max_lifetime_ticks": self.max_ticks,
            "sum_lifetimes_ticks": self.total_ticks,
        }
        if scoring:
            if self.scored != self.completed or self.expired != self.intrinsic + self.isolation_recoverable:
                raise ValueError("queue scores do not reconcile")
            result["queue"] = {
                "scored": self.scored,
                "expired": self.expired,
                "intrinsic": self.intrinsic,
                "isolation_recoverable": self.isolation_recoverable,
            }
        return result


def tagged_rows(ticker, snapshots):
    for snapshot in snapshots:
        yield ticker, snapshot


def rows_with_completions(merged, service_ticks, owners):
    if service_ticks is None:
        for ticker, snapshot in merged:
            yield ticker, snapshot, None
        return
    rows, arrivals = tee(merged)
    jobs = (Job(ticker, snapshot.time_ticks, service_ticks) for ticker, snapshot in arrivals)
    for row, completion in zip_longest(rows, fifo_completions(jobs, owners)):
        if row is None or completion is None:
            raise ValueError("merged rows and queue completions did not match")
        ticker, snapshot = row
        yield ticker, snapshot, completion


def summarize(streams, reverse_tickers=False, *, service_ticks=None, owners=None):
    priority = {ticker: rank for rank, ticker in enumerate(sorted(streams, reverse=reverse_tickers))}
    summaries = {ticker: SymbolSummary() for ticker in streams}
    order_digest = hashlib.sha256()
    cross_groups = cross_rows = groups = rows = 0
    merged = heapq.merge(
        *(tagged_rows(ticker, snapshots) for ticker, snapshots in streams.items()),
        key=lambda item: (item[1].time_ticks, priority[item[0]], item[1].source_row),
    )
    timed_rows = rows_with_completions(merged, service_ticks, owners)
    for timestamp, group in groupby(timed_rows, key=lambda item: item[1].time_ticks):
        groups += 1
        tickers = set()
        group_rows = 0
        for ticker, snapshot, completion in group:
            summaries[ticker].observe(snapshot, completion)
            tickers.add(ticker)
            group_rows += 1
            order_digest.update(f"{timestamp},{ticker},{snapshot.source_row}\n".encode("ascii"))
        rows += group_rows
        if len(tickers) > 1:
            cross_groups += 1
            cross_rows += group_rows
    return {
        "rows": rows,
        "timestamp_groups": groups,
        "cross_symbol_tie_groups": cross_groups,
        "rows_in_cross_symbol_ties": cross_rows,
        "order_sha256": order_digest.hexdigest(),
        "symbols": {ticker: summary.finish(scoring=service_ticks is not None) for ticker, summary in summaries.items()},
    }


def inspect_directory(directory, reverse_tickers, picosecond_literals, *, service_ticks=None, owners=None):
    paths, digests = {}, {}
    with ExitStack() as inputs:
        def source(name):
            paths[name] = directory/name
            digests[name] = hashlib.sha256()
            stream = inputs.enter_context(paths[name].open(encoding="ascii", newline=""))
            return checked_rows(stream, digests[name])

        streams = {}
        for ticker in TICKERS:
            prefix = f"{ticker}_2012-06-21_34200000_57600000"
            streams[ticker] = paired_snapshots(
                source(f"{prefix}_message_10.csv"), source(f"{prefix}_orderbook_10.csv"), 10,
                picosecond_literals=picosecond_literals,
            )
        result = summarize(streams, reverse_tickers, service_ticks=service_ticks, owners=owners)
    result["source_sha256"] = verify_sources(paths, digests)
    return result


def compare_orders(directory, picosecond_literals):
    primary = inspect_directory(directory, False, picosecond_literals)
    reverse = inspect_directory(directory, True, picosecond_literals)
    primary_order = primary.pop("order_sha256")
    reverse_order = reverse.pop("order_sha256")
    if primary != reverse:
        raise ValueError("source bytes or order-independent summaries changed between tie orders")
    if (primary_order != reverse_order) != bool(primary["cross_symbol_tie_groups"]):
        raise ValueError("order digests disagree with cross-symbol tie count")
    primary["order_sha256"] = {"ticker_ascending": primary_order, "ticker_descending": reverse_order}
    return primary


def compare_queue_runs(directory, picosecond_literals, service_ns):
    service_ticks = service_ns * (1000 if picosecond_literals else 1)
    shared_owners = dict.fromkeys(TICKERS, 0)
    dedicated_owners = {ticker: worker for worker, ticker in enumerate(TICKERS)}
    shared = inspect_directory(directory, False, picosecond_literals, service_ticks=service_ticks, owners=shared_owners)
    dedicated = inspect_directory(
        directory, False, picosecond_literals, service_ticks=service_ticks, owners=dedicated_owners,
    )
    shared_total = Counter()
    dedicated_total = Counter()
    by_ticker = {}
    for ticker in TICKERS:
        shared_queue = shared["symbols"][ticker].pop("queue")
        dedicated_queue = dedicated["symbols"][ticker].pop("queue")
        shared_total.update(shared_queue)
        dedicated_total.update(dedicated_queue)
        if shared_queue["intrinsic"] != dedicated_queue["intrinsic"] or dedicated_queue["isolation_recoverable"]:
            raise ValueError(f"dedicated-worker control failed for {ticker}")
        by_ticker[ticker] = {"shared": shared_queue, "dedicated": dedicated_queue}
    if shared != dedicated:
        raise ValueError("source bytes, input order or version summaries changed between assignments")
    for ticker, scores in by_ticker.items():
        shared["symbols"][ticker]["queue_checks"] = scores
    shared["queue_checks"] = {"shared": dict(shared_total), "dedicated": dict(dedicated_total)}
    shared["service_ns_per_row"] = service_ns
    shared["owners"] = {"shared": shared_owners, "dedicated": dedicated_owners}
    return shared


def main():
    parser = argparse.ArgumentParser(description="Check both tie orders on five local sample CSV pairs.")
    parser.add_argument("directory", type=Path)
    parser.add_argument("--picosecond-literals", action="store_true", help="Preserve up to 12 decimal digits.")
    parser.add_argument("--score-service-ns", type=int, help="Compare shared and dedicated queues at this fixed cost.")
    args = parser.parse_args()
    if args.score_service_ns is not None and args.score_service_ns < 0:
        parser.error("--score-service-ns must be nonnegative")
    try:
        if args.score_service_ns is not None:
            receipt = compare_queue_runs(args.directory, args.picosecond_literals, args.score_service_ns)
            receipt["time_unit"] = "ps" if args.picosecond_literals else "ns"
            print(json.dumps(receipt, indent=2, sort_keys=True))
            return
        primary = compare_orders(args.directory, args.picosecond_literals)
    except (OSError, ValueError, csv.Error) as error:
        parser.exit(1, f"sample merge failed: {error}\n")
    primary["time_unit"] = "ps" if args.picosecond_literals else "ns"
    print(json.dumps(primary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
