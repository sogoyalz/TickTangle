"""Sparse greedy placement for squared bucket overload."""

from collections import Counter


def squared_excess(work_ns, bucket_ns):
    return max(0, work_ns - bucket_ns) ** 2


def place_co_burst(demand, workers, bucket_ns):
    """Return owners, their objective, and whether the objective distinguished worker choices.

    Demand maps each symbol to its nonempty (training date, bucket) work.
    """
    return _greedy(demand, workers, bucket_ns)


def place_squared_load(demand, workers):
    """Minimize the sum of squared worker loads, even below bucket capacity."""
    return _greedy(demand, workers, 0)


def _greedy(demand, workers, bucket_ns):
    loads = [Counter() for _ in range(workers)]
    assigned_work = [0] * workers
    assigned_symbols = [0] * workers
    totals = {symbol: sum(buckets.values()) for symbol, buckets in demand.items()}
    owners = {}
    objective = 0
    discriminated = False
    for symbol in sorted(demand, key=lambda key: (-totals[key], key)):
        buckets = demand[symbol]
        increments = []
        for worker_loads in loads:
            increments.append(sum(
                squared_excess(worker_loads[bucket] + work, bucket_ns)
                - squared_excess(worker_loads[bucket], bucket_ns)
                for bucket, work in buckets.items()
            ))
        worker = min(range(workers), key=lambda index: (
            increments[index], assigned_work[index], assigned_symbols[index], index
        ))
        discriminated |= any(change != increments[worker] for change in increments)
        owners[symbol] = worker
        objective += increments[worker]
        loads[worker].update(buckets)
        assigned_work[worker] += totals[symbol]
        assigned_symbols[worker] += 1
    return owners, objective, discriminated


def placement_objective(demand, owners, bucket_ns):
    loads = Counter()
    for symbol, buckets in demand.items():
        for bucket, work in buckets.items():
            loads[owners[symbol], bucket] += work
    return sum(squared_excess(load, bucket_ns) for load in loads.values())
