"""X9 exact FIFO controls. All units are synthetic integer ticks."""
import json
from queue_scoring import Job, fifo_completions, score_version

# A and B share one worker. C and D share the other.
OWNERS = dict(A=0, B=0, C=1, D=1)
CASES = {
    "uniform": ((2,2,2,2), (0,1,2,3)),
    "heavy": ((5,1,1,1), (0,1,2,3)),
    "aligned": ((2,2,2,2), (0,0,0,0)),
    "disjoint": ((2,2,2,2), (0,2,0,2)),
}


def control(counts, offsets):
    # Each symbol publishes once per period at the final job of its burst.
    # A third period supplies real successors for the second period.
    jobs, barriers = [], {}
    for cycle in range(3):
        for loc in sorted(range(4), key=offsets.__getitem__):
            name = "ABCD"[loc]
            jobs.extend([Job(name, 5*cycle+offsets[loc], 1)]*counts[loc])
            barriers[cycle, name] = len(jobs)-1
    completions = list(fifo_completions(jobs, OWNERS))
    waits = [c.shared_start-c.arrival for c in completions[:16]]
    scores = [score_version(completions[barriers[i,name]],jobs[barriers[i+1,name]].arrival)
              for i in range(2) for name in OWNERS]
    return dict(jobs=len(waits), cost=sum(j.service for j in jobs[:16]), max_wait=max(waits),
                sum_wait=sum(waits), eligible=len(scores), intrinsic=sum(s.intrinsic for s in scores),
                recoverable=sum(s.isolation_recoverable for s in scores))


if __name__ == "__main__":
    print(json.dumps({name: control(*case) for name, case in CASES.items()}, indent=2))
