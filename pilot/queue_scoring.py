from typing import NamedTuple


class Job(NamedTuple):
    symbol: str
    arrival: int
    service: int


class Completion(NamedTuple):
    arrival: int
    shared_start: int
    shared_finish: int
    isolated_finish: int


class Score(NamedTuple):
    expired: bool
    intrinsic: bool
    isolation_recoverable: bool


def fifo_completions(jobs, owners):
    """Yield one completion per job in caller-supplied order, using one integer time unit."""
    worker_finish = {}
    symbol_finish = {}
    previous_arrival = 0
    for job in jobs:
        if type(job.arrival) is not int or type(job.service) is not int:
            raise ValueError("arrival and service must be integer ticks")
        if job.arrival < previous_arrival or job.service < 0:
            raise ValueError("arrivals must be nonnegative and nondecreasing; service must be nonnegative")
        if job.symbol not in owners:
            raise ValueError(f"no worker assigned for {job.symbol}")
        previous_arrival = job.arrival

        worker = owners[job.symbol]
        shared_start = max(job.arrival, worker_finish.get(worker, 0))
        shared_finish = shared_start + job.service
        isolated_finish = max(job.arrival, symbol_finish.get(job.symbol, 0)) + job.service
        worker_finish[worker] = shared_finish
        symbol_finish[job.symbol] = isolated_finish
        yield Completion(job.arrival, shared_start, shared_finish, isolated_finish)


def score_version(completion, successor_arrival):
    """Score a barrier against a later same-episode successor, or censor it."""
    if successor_arrival is None:
        return None
    if type(successor_arrival) is not int or successor_arrival <= completion.arrival:
        raise ValueError("successor must arrive strictly after the barrier in integer ticks")
    expired = completion.shared_finish >= successor_arrival
    intrinsic = completion.isolated_finish >= successor_arrival
    return Score(expired, intrinsic, expired and not intrinsic)
