"""Hand-checkable quote expiration examples, in model time."""
from queue_scoring import Job, fifo_completions, score_version


def example(name, unit, inputs, deadline, expected):
    jobs = [Job(*row) for row in inputs]
    owners = dict.fromkeys((j.symbol for j in jobs), 0)
    trace = list(fifo_completions(jobs, owners))
    barrier = trace[-1]
    outcome = score_version(barrier, deadline)
    label = "intrinsic" if outcome.intrinsic else "recoverable" if outcome.expired else "on time"
    removed = {}
    for rival in sorted(set(owners)-{"A"}):
        without = (j for j in jobs if j.symbol != rival)
        removed[rival] = list(fifo_completions(without, owners))[-1].shared_finish
    actual = barrier.shared_finish, barrier.isolated_finish, label, removed
    if actual != expected:
        raise RuntimeError(f"{name} disagrees with the hand calculation")
    print(f"\n{name} ({unit})    instrument@arrival [shared start, finish)    own finish")
    for job, clock in zip(jobs, trace):
        print(f"  {job.symbol}@{job.arrival:<4} [{clock.shared_start:>2}, {clock.shared_finish:>2})    {clock.isolated_finish:>2}")
    print(f"  A deadline {deadline}    {label}    extra delay {barrier.shared_finish-barrier.isolated_finish}")
    for rival, finish in removed.items():
        print(f"  Without {rival}, A finishes at {finish}    {'rescued' if finish < deadline else 'still expired'}")


if __name__ == "__main__":
    print("Synthetic FIFO model. A is the target. Its last job publishes a price pair.")
    print("A finish at or after the next price change is too late.")
    example("Audit", "ns", [("A",4,4),("A",10,4),("B",20,4),("A",20,4)],26,(28,24,"recoverable",{"B":24}))
    example("F2", "us", [("B",0,8),("A",1,1)],6,(9,2,"recoverable",{"B":2}))
    rivals = [("B",0,3),("C",0,3),("A",1,1)]
    example("F3", "us", rivals,5,(7,2,"recoverable",{"B":4,"C":4}))
    example("F4", "us", [("A",0,8),("A",1,1)],6,(9,9,"intrinsic",{}))
    example("F7", "us", [("B",0,4),("A",1,2),("A",3,1)],6,(7,4,"recoverable",{"B":4}))
    example("F15", "us", rivals,4,(7,2,"recoverable",{"B":4,"C":4}))
    print("\nF3 has one miss with two possible rescues. F15 needs both rivals removed.")
