# 10 · Who delayed this version?

**Primary:** two virtual queues, not two timed executions. Use the [same calendar and costs](03_RESEARCH_FORMULATION.md). Removing other symbols inside the worker changes no admissions or service draws. This is a causal intervention **inside this deterministic system**; it does not assign blame for an observed exchange delay.

## Exact algorithm

    stable job order, precomputed version barriers and next deadlines
    for job j with symbol x assigned to w:
        start = max(ready[j], shared[w]); shared[w] = start + cost[j]
        alone[x] = max(ready[j], alone[x]) + cost[j]
        if j closes a version: record both clocks, start, cost and version ID
    join deadlines and eligibility offline; never consult them while scheduling

The isolated clock is shared across all tested placements. With N jobs, K symbols, W workers, cost is O(N) time and O(K+W) clocks plus streamed output per map. No K separate full-feed runs. For fixed costs, each retained predecessor finishes no later after a deletion; taking max with the same arrival preserves that inequality. This proves the bound and supplies an executable invariant. It does **not** prove that a fixed W can recover P; dedicating a machine to each ticker is an oracle.

## Forensic receipt · invented fixture F2, times in µs

|Field|Value|
|---|---|
|Run, clock, assumptions|fixture, modeled, FIFO nonpreemptive, zero dispatch, fixed services|
|Version / instrument / worker|A:1 / A / 0|
|Arrival, next, lifetime|1, 6, 5|
|Start, queue, service|8, 7, 1|
|Shared finish, isolated finish, extra|9, 2, 7|
|Expired / intrinsic / isolation-recoverable|yes / no / yes|
|Evidence|B:1 occupied [0,8); residual at arrival 7. Removing B advances finish to 2.|

Real rows also carry data hash, sequence range, group and packet IDs, before/after prices, allocation hash, method, timer units, eligibility, confidence flags and measured vs simulated provenance. Retain a bounded sample including negatives, worst cases and random examples, not just picturesque events. Do not distribute raw customer data.

## Alternatives and failure modes

Let b be jobs from the last idle point through this barrier, k distinct rivals there. Define F(S) as finish with target plus rivals S, preserving order; v(S) can be F(S)−F(∅) or a binary miss change. Choose and label one.

|Method|Cost per selected episode|What is exact|Caveat / purpose|
|---|---|---|---|
|Residual work at arrival|O(b), or instrument queue counters|In-service residual + queued work by owner for a work-conserving single server|Descriptive. A's own queued jobs can carry earlier B delay. Not Δ.|
|Isolation|Streaming above|Total modeled group effect|No unique division among rivals; mandatory.|
|Remove one, leave others|O(kb), O(b) stored|F(all)−F(all except j), and whether miss flips|Marginal intervention. Overlapping or redundant effects; never sum as the group effect.|
|Sequential add-back|O(kb)|Telescoping differences equal total|Sensitive to chosen order. Show reversed ordering.|
|Shapley-style|O(2^k b + k2^k) cached, or O(mkb) for m random orders|Average sequential contribution, exact if exhaustive|Model allocation, not physical fault. Sample uncertainty; only if a specific allocation question remains.|
|Machine intervention|Repeated matched streams, storage for timings|Observed configuration contrast|Costs change with cache, allocation, branch prediction, scheduler and dispatch. No per-job monotonicity.|

For a busy episode, start from a certified shared idle boundary immediately preceding the implicated chain, including all earlier tied jobs. Deletion cannot create a longer busy prefix. If no checkpoint, replay from session start. For ordered counterfactuals never reverse within-symbol jobs. On long episodes bound the number of examples, not the history silently. The isolated baseline still uses each target's entire history.

**Counterexample:** B and C each cost 3 at 0. A arrives at 1, costs 1 and expires at 5. All finish A at 7; either removal yields 4. Two single removals each count a rescue, but only one quote was missed. With deadline 4, neither single removal rescues; both together do. This is why a list of nearby symbols is not a proof.

**Hardware bridge:** keep dispatch and other workers active, change only a precomputed whole placement and repeat in randomized blocks. Check service distributions and state hashes. Replay recorded costs under the fixed-cost model as a diagnostic, not independent validation. Compare predictions on untouched windows; if direction changes or scheduler effects dominate, report disagreement. No claims about cache causality from a trace without supporting measurements. See [tests](15_TESTING_STRATEGY.md).
