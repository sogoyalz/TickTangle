# 05 · Four-week falsification pilot

**Decision, not demo:** is there enough isolation-recoverable expiration at normal speed to justify months of engineering? Budget 42 focused hours. Stop at the time cap and mark unresolved gates inconclusive. A Python loop over billions of full books is not the pilot. [Tasks](docs/design/TASKS.md) · [definitions](docs/design/03_RESEARCH_FORMULATION.md) · [data links](04_DATASET_GUIDE.md).

## Week 1 · Mechanics before scale

Use standard Python (csv, heapq, zipfile, decimal, hashlib), optionally NumPy and Matplotlib. No notebook state as evidence. Hand-check tests F1–F8. Start with AAPL, then merge the five depth-10 June 2012 streams one row per file at a time. Require equal paired row counts. Read the first four book columns as ask price, ask size, bid price, bid size. Skip no rows for service estimation except explicitly unsupported types; segment on invalid states. Use lexicographic ticker and source row only as **synthetic** cross-symbol tie-breaks; repeat reverse and report tie share. Calculate version lifetimes and both FIFO finishes. Expect exact fixture outcomes, not a particular market result. No viability decision from these files.

## Weeks 2–3 · Minimum credible traffic test

1. Predeclare targets AAPL, MSFT, NVDA, TSLA, AMZN, INTC, CSCO, QQQ, SPY and IBM if present; report missing ones. Include ETFs as a separate stratum. The claim is for these targets, not the whole market. Use all symbols for competing work. Full-day training traffic Dec 8 if feasible; minimum aligned pilot windows **10:00–10:05, 12:00–12:05, 15:30–15:35 ET** Dec 8 and 9. These are comparison windows, not guaranteed calm. Dec 10 13:55–14:05 is optional development stress, never a substitute for normal periods.
2. Benchmark a bounded prefix for throughput and RAM first. Estimated wall hours = expected uncompressed bytes / sustained decoded bytes/s / 3600. Sequential gzip cannot be randomly entered at noon. Stream from initialization through the final successor or boundary. Count all jobs by type and ticker, maintain full state **only on targets**, and track control messages. Outside windows still carry worker finish and book state. If storing windows only, save initialization/checkpoints and replay from a demonstrated idle point for each assignment; never assume reset at the cut. Label by arrival in window; read beyond for deadlines.
3. Minimal future reader: big-endian length, type, locate, time, R/H/S and [order deltas](docs/design/08_ORDER_BOOK_DESIGN.md). A compiled streaming reducer or verified existing parser is preferable if the Python prefix predicts >6 unattended hours/day. Keep parsing, training summaries and event reduction separate. No lossy subsampling of competitors. If raw decoding overruns the cap, defer the decision to P2; do not manufacture a verdict.
4. First day: summary of counts, work and peaks for **all** symbols. Construct stable hash, count-balanced and individual peak maps using Dec 8 only. Second day: stream both shared and own-symbol clocks per cost, two and four workers; one worker is a diagnostic. A fixed unseen-symbol rule and the same jobs apply to all maps. Avoid a Cartesian sweep at first: use 300 ns for comparisons, other costs for hash and count, expanding only as needed. Replay 1× only. Re-run with all baselines after calibration before promotion.

### A cheaper check before implementing any order book

As soon as ordered `(time, symbol, type)` rows exist, measure delays for **all potential target jobs**. For a target job at t, let g be the next strictly later input time containing any job of that symbol. A real superseding price change cannot arrive earlier than g: it requires a subsequent mutation. Thus every genuine P must have `f_shared ≥ g` and `f_shared > f_alone`. Count such jobs as candidates. Retain a pending row across window edges; censor a job with no later event only after reaching a verified boundary. This superset is conservative because many jobs never change prices and several can occur in one group. Its size bounds the **count**, not the rate. Apply only to the same clock, grouping and costs.

If this count is below 100 across the two pilot dates for every plausible cost, those runs cannot satisfy the 100-witness gate even under the most generous price labels. Reassess exposure and costs before spending weeks on full reconstruction. A large candidate count proves nothing positive; only book replay can promote a candidate to an actual miss. This screening path makes the four-week pilot tractable even when the full reader is deferred.

## Cost sanity

[CppTrader, M10](docs/design/REFERENCES.md) reports 24 ns/message for a handler and 309 ns/message in one market-manager example, both tied to benchmark throughput and distinct work. They are neither percentiles nor your measured service costs. Use **50, 100, 300, 600, 1,000 ns per state job** as hypothetical brackets, not as five confirmations. No delays inserted into native code. Label the largest two exploratory. If only stretched assumptions yield a result, pause.

For calibration, later time repeated blocks of real in-memory jobs and verified state transitions without I/O. Record machine, input mix, working set, empty harness and batching. For each type, sample intervals in representative mixes; include lookup, mutation and visibility check, not time waiting for input. Compare predicted block sums to held-back actual blocks, stratify by message type and hot/cold symbol; include dispersion and a sensitivity with observed cost sequences held fixed across maps. If aggregate error exceeds 20% on a held-back mix or rankings depend on unsupported cost choices, withhold a native-cost conclusion. The threshold is a planning choice. Without a matching benchmark the pilot can green-light **calibration only**.

## Computation and outputs

    for ordered group at effective time t:
        advance each affected worker and symbol clock for every job
        update target states; retain last barrier finish for each target
        for each target with net valid changed price:
            score its prior pending version using deadline t, if comparable
            remember this barrier and both finishes; discard pending on boundary
    censor pending at session end; reconcile all counts

Store `inventory.csv` (date, symbol, type, jobs, effective-time inversions), `buckets` (symbol, bucket, work_ns), `versions` (ID, deadline, finishes, flags), `summary.csv` (clock, date, interval, map, workers, cost, N, E, I, P, Δ quantiles, utilization), `witnesses` (bounded examples), `decision.md` and run manifest. Use integer ns. Inspect:

- Heatmap of top symbols by occupied 100 µs work buckets; peak/median busy-bucket demand, top-10 share and max/mean assigned work. Define overlap as fraction of a target's top 1% nonempty training-threshold buckets containing another above-threshold symbol. Compare with shifted controls and a 1 ms scale. Report empty-bucket share and ties.
- Lifetime empirical distribution and count of price versions per second. Plot P per 10,000 versus cost with intrinsic misses separately. Show paired map differences by interval; no smoothing that removes spikes.
- Pilot storage: five CSV pairs under 1 GB expanded; two raw archives ~16.7 GB compressed. Process one at a time. A hypothetical 10 million 32-byte jobs take 320 MB packed, not Python objects. Allow 30–50 GB free for streamed pilot and scratch; estimate 2–8 GB working RAM then replace with observed peak. No dense symbol-by-nanosecond arrays.

## Decision table · set before viewing outcomes

These are **engineering screens, not statistical or financial significance**. Use two workers as the primary pilot, four as sensitivity, 1× hash with the fixed seed in [placement](docs/design/11_PLACEMENT_ALGORITHMS.md). Require reconciled inputs, exact fixtures, no unresolved gaps, at least 100,000 eligible pooled target versions across both dates and observations on each date. Report counts by target, date and interval. Less coverage means insufficient evidence, not zero effect.

|Observation|Action|
|---|---|
|At least 100 P, ≥1 per 10k pooled, ≥10 P on each date in ≥2 distinct minutes per date, present at two adjacent 50–300 ns settings|Provisional go to P1–P2. Recheck floor at calibrated cost before full research. Do not require an optimizer win.|
|Visible only at ≥600 ns, only one spike or severe overload|No broad claim. Check calibration, clocks and boundary grouping; narrow to overload/announcement case if genuine.|
|After calibration, count/peak baseline leaves <20 P or <10% of hash P on development comparison, or no stable overlap beyond shifts|Keep profiler and baselines. Skip bespoke optimizer unless separately justified.|
|Credible misses remain, enough distinct episodes and stable overlap|Proceed to the frozen comparison; ensure queue isn't simply unbounded under every map.|
|Mostly I, very little P|Reframe as intrinsic burst and freshness limits; do not add artificial work.|
|No legal usable feed, unreconciled state, or signal below floor across credible settings after one corrective pass|Stop empirical placement project. Report detection limits, educational fixtures and exact scope; do not keep searching for favorable dates.|

Before advancing, independently replay ten witnesses from the last idle boundary. Verify E=I+P and zero P when each symbol has a dedicated worker. Never tune these gates after seeing the answer without versioning a new exploratory study.
