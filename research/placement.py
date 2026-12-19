"""Greedy co-burst assignment for packed sparse bucket demand."""

import sys
from pathlib import Path
from array import array
from collections import Counter, defaultdict

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python/placement"))
from baselines import pack
from co_burst import squared_excess


def fit(counts, demand, buckets, bucket_ns=100000):
    if (
        not counts
        or type(bucket_ns) is not int or bucket_ns <= 0
        or type(buckets) is not int
        or buckets < 0
        or not demand.keys() <= counts.keys()
    ):
        raise ValueError("invalid training inventory")
    for name, total in counts.items():
        if not name or type(total) is not int or total < 0:
            raise ValueError("invalid symbol count")
        last, subtotal = -1, 0
        series = demand.get(name, ())
        if iter(series) is series:
            raise ValueError("bucket demand must be reusable")
        for code in series:
            if type(code) is not int or code < 0:
                raise ValueError("invalid packed demand")
            index, jobs = divmod(code, 2**32)
            if not last < index < buckets:
                raise ValueError("duplicate or unordered bucket")
            last = index
            subtotal += jobs
        if subtotal > total:
            raise ValueError("bucket counts exceed full workload")
    control = pack({s: {"work_ns": 300 * n} for s, n in counts.items()}, 2, "work_ns")
    owners = {}
    loads = [0, 0]
    sizes = [0, 0]
    busy = [[0] * buckets for _ in range(2)]
    discriminated = 0
    objective = 0
    for s in sorted(counts, key=lambda k: (-counts[k], k)):
        scores = [0, 0]
        for code in demand.get(s, ()):
            b, n = divmod(code, 2**32)
            for w in (0, 1):
                a = busy[w][b]
                scores[w] += squared_excess((a + n) * 300, bucket_ns) - squared_excess(
                    a * 300, bucket_ns
                )
        w = min(range(2), key=lambda j: (scores[j], loads[j], sizes[j], j))
        owners[s] = w
        loads[w] += counts[s]
        sizes[w] += 1
        discriminated += scores[0] != scores[1]
        objective += scores[w]
        for code in demand.get(s, ()):
            b, n = divmod(code, 2**32)
            busy[w][b] += n
    return (
        control,
        owners,
        dict(loads=loads, choices=discriminated, objective=objective),
    )


def fit_files(paths):
    """Combine independently extracted sessions, never merging buckets across dates."""
    counts = Counter()
    demand = defaultdict(lambda: array("Q"))
    buckets = 0
    inputs = set()
    for path in paths:
        identity = path.stat()
        key = (identity.st_dev, identity.st_ino)
        if key in inputs:
            raise ValueError("duplicate file")
        inputs.add(key)
        totals = {}
        partial = Counter()
        previous = -1
        volume = 0
        with path.open(encoding="ascii") as source:
            for line in source:
                label, name, value = line.rstrip("\n").split("\t")
                n = int(value)
                if (
                    not name
                    or name.rstrip() != name
                    or len(name) > 8
                    or not name.isprintable()
                ):
                    raise ValueError("bad symbol")
                if label == "T":
                    if name in totals or n < 0:
                        raise ValueError("bad total")
                    totals[name] = n
                    continue
                timestamp = int(label)
                if totals or not 0 <= timestamp < 864000000 or not 0 < n < 2**32:
                    raise ValueError("invalid bucket row")
                if timestamp != previous:
                    if timestamp < previous or (previous >= 0 and volume <= 333):
                        raise ValueError("unordered or undersized bucket")
                    previous = timestamp
                    buckets += 1
                    volume = 0
                partial[name] += n
                volume += n
                demand[name].append(((buckets - 1) << 32) + n)
        if (
            not totals
            or (previous >= 0 and volume <= 333)
            or any(n > totals.get(s, -1) for s, n in partial.items())
        ):
            raise ValueError("incomplete training session")
        counts.update(totals)
    return fit(counts, demand, buckets)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sessions", nargs="+", type=Path)
    args = parser.parse_args()
    cpu, candidate, metrics = fit_files(args.sessions)
    with args.output.open("x", encoding="ascii") as dst:
        for symbol in sorted(cpu):
            print(symbol, cpu[symbol], candidate[symbol], sep="\t", file=dst)
    print(metrics)
